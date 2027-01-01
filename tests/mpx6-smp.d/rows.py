"""SMP stage 2's rows: user code on every processor under one kernel lock.

  rows.py SERIAL --kind KIND --smp N [--cap C] [--boot K] [--scaling gate|report] [--host-cpus K]
          [--qemu-status S] [--expected JSON] [--elf KERNEL.elf | --symbols NM.txt]

SERIAL is one boot's transcript (tests/mpx6-smp boots tests/mpx6-smp.d/probe.c, or bench.c for
`build`); SERIAL.meta is tools/qemu-run's (its `accel:` line: a timed bound is gated under KVM alone
and printed under TCG); SERIAL.cmdK are the monitor's answers where the suite asked for register
dumps (`stop`, `info registers -a`, `cont`, three times: dumps in .cmd2, .cmd5, .cmd8); SERIAL.times
is build.py's host-observed batch times. --host-cpus is how many host CPUs the boot's QEMU had (the take's
`nproc`): a timed bound is gated only under KVM and only when the boot's processors fit them (N virtual
processors on fewer host threads cannot all run at once, whatever the kernel does); otherwise it is printed.

What stage 2 prints, and these rows read (the kernel's text is defined here):
  /proc/pax-cpus, after stage 1's head lines (`available`, `active`, `source`, `online-capable`,
  `disabled`, `started`, `idle`), then `heap-started 0|1`, whether the kernel's heap was started (the
  console kernel starts none: 0). `active` is the processors that run threads. A line a
  processor:
    cpu 0 apic A boot current pid P|kernel|idle ticks T user U resched R kthreads K tlb S nmis N
    cpu I apic A runs current pid P|kernel|idle ticks T user U resched R kthreads K tlb S wakes W nmis N
    cpu I apic A idle current idle ticks T wakes W nmis N        (stage 1's: left out by pax.cpus=N)
    cpu I apic A stopped cause C rip 0x<R> | never entered | parked   (stage 1's)
  each boot, runs and idle line ending ` klock-wait C klock-free F klock-waits K` (the kernel lock's wait counters:
  TSC cycles this processor waited in kernel/klock's `enter` from its first look that did not take the lock, the part
  of them it found the lock free on another's turn, and the entries that waited, since the boot), after the line
  `klock passovers P pass-cycles B` (the turns passed over since the boot and the bound in cycles).
  `user` this processor's ticks that interrupted ring 3; `resched` the RESCHED IPIs it took; `kthreads`
  its switches to a kernel thread (0 on every processor but CPU 0, which alone runs them); `tlb` the
  shootdown requests it answered; `pid` the running thread's id (gettid). /sys/devices/system/cpu/
  online `0-(N-1)`, sched_getaffinity N bits, sched_setaffinity accepted (0), /proc/self/status's
  `Cpus_allowed` the mask in hex and `Cpus_allowed_list` as online. At the end, after the processes
  are ended (`PAX: the end: …`) and before the end's own line (`user: <name> pid <p> reboot(2): …`):
    cpus: N application processors stopped for the end

The kinds and their rows (every row of the default kind starts with the gate `active N`):
  rows        SMP-ACTIVE   the real count everywhere user space reads it (above).
              SMP-RUN      N workers of one second of work each, three rounds, after one alone: every
                           processor's `user` ticks gain half the phase's ticks or more; N-1 processors
                           at least seen running a worker in the sampler's reads; each worker's CPU
                           time 0.8 of the lone worker's or more; statuses 0; under KVM the N-worker
                           wall 1.5 times the lone wall or less (minimum of three rounds each). The ring-3
                           ticks and the processors seen are held only where N fits the host's CPUs
                           (--host-cpus), under KVM or TCG; otherwise printed with the reason. The CPU
                           share is held where the timed bounds are (KVM, N fitting the host's CPUs):
                           the work is a loop count calibrated at boot, so its CPU time is the
                           processor's speed at the time, and under TCG the guest's TSC follows the
                           host's clock (on a shared host the lone worker read 361, 889 and 475 ms for
                           one second of work in one boot); elsewhere it is printed with the reason.
              SMP-TLB      B spins on a page on another processor: A's mprotect(PROT_NONE) makes B
                           fault (4 of 5 rounds within 1 ms under KVM), A's MAP_FIXED over the page
                           and a write of a new pattern leave B no stale read and no SIGSEGV (a fault
                           in the replacement's window runs again once routed), a shootdown counted
                           (`tlb`) each time; B running elsewhere at each change.
              SMP-SIGNAL   SIGUSR1 and tgkill to a thread spinning elsewhere handled (8 of 9 within 2 ms
                           under KVM; tgkill on the thread it named), SIGKILL to the reaped status
                           (4 of 5 within 2 ms under KVM), SIGSTOP held and SIGCONT resumed; every
                           processor a target was signalled on took a RESCHED across the row (`resched`
                           before and after: the raise paths' RESCHED, on both accelerators); the sleeper,
                           a SIGUSR1 to a process whose main thread blocks it and spins, taken by its
                           sleeping second thread, thirty times: under KVM every one within 5 ms and 27 of
                           30 within 2 ms, each latency and the worst printed; and twenty rounds of ten sent
                           5 ms apart with the main thread asleep between (tests/mpx3-threads' takers): under
                           KVM every round ten taken, each within 5 ms of its send (a pending signal ends the
                           sleep at once), with the kernel's signal counts printed (set, merged, taken, sleeps
                           entered with one pending).
              SMP-EXIT     exit_group from the main thread and from a sibling with four threads running,
                           execve from a sibling with the others running: statuses 0x700, 0x800,
                           0x900; min(4, N) of the group seen running at once; MemFree after four
                           exec rounds within 64 kB of before, each read once the round's threads are
                           off every processor (the main thread, which the exec leaves with no pid, by
                           `current kernel`) and a wait4 with no child has run the kernel's reap (what
                           each round's settle gave back printed); no processor stopped.
              SMP-WAIT     16 children of 20 to 320 ms of work: 16 statuses right, the children's CPU
                           0.8 of the work or more (held where SMP-RUN's CPU share is), and the children
                           ran on max(2, min(N, 16) - 1)
                           processors by the kernel's ring-3 ticks (two at least each), the ones missed
                           printed on every boot; the sampler's sightings, each processor's RESCHEDs
                           over the window, where the sampler sat and each processor's idle reads
                           printed, not judged.
  stress      SMP-LOCK     ten processes for SECS seconds (four fork-exit-wait loops, two pipe
                           ping-pongs, two futex ping-pong thread pairs, a map/protect/unmap churner
                           beside a reader thread, a signal storm): every count right, every status
                           0, every processor's `user` gained, no PANIC, no
                           stopped processor, no slot on two processors, no program killed by a fault.
  end-halt, end-poweroff, end-reboot
              SMP-END      a spinner a processor, then root's reboot(2): the line above once, after
                           `PAX: the end:` and before the end's line; for halt, every application
                           processor halted (HLT=1) with interrupts off in the kernel in the last dump;
                           for power-off and restart, QEMU ended by itself (--qemu-status 0).
  nosmp       SMP-NOSMP    stage 1's `nosmp`: the boot line, `started 1`, `active 1`, the processors
                           outside the kernel (TCG: halted in pax_ap_park), and every other row
                           `NOT-ASKED … one processor: not asked`. A regression guard: green at stage 1.
  one         SMP-ONE      at -smp 1: no `cpus:` line, `started 1`, `active 1`; the rest not asked.
  one, nosmp  KLOCK-WAIT-ZERO  one processor runs: every read's klock-wait, klock-free and klock-waits 0 on each
                           processor's line, and `klock passovers 0`.
  every kind whose /proc/pax-cpus reads carry the wait counters
              KLOCK-WAIT-SAMPLE  each read's `klock wait-every E` line and each processor's `klock-timed T`, and T
                           exactly ceil(klock-waits / E) (kernel/klock's countdown times a processor's first waited
                           entry, then one in E); silent on a kernel before the wait counters.
  every kind whose probe read /proc/pax-held (`SMP-HELD <tag> begin`, `missing`)
              KLOCK-HELD-SAMPLE  the kernel lock's held counter: each read present and whole (its `every`, `hz` and
                           `cpus` line, the totals and a line for each processor it counts), and on each processor
                           its timed takes exactly ceil(takes / every) (kernel/klock's countdown starts at 0, so a
                           processor's first take is timed). Silent in a boot with no such read.
  every kind whose probe read /proc/pax-calls beside /proc/pax-held (`SMP-CALLS <tag> begin`, `missing`)
              KLOCK-HELD-CALLS  (the detail kind alone: its kernel built with --klock-detail) the per-call table: each read present and whole (its `klock-calls` line, a line a call
                           number, no line cut by the page); the calls' fresh takes summed by the held counter's class
                           equal the header's for file, memory, futex and process (other: at most, the class also
                           holding takes outside a call); each call's path-walk and user-copy cycles within its held
                           cycles; in the one-processor kinds, call 202's takes over the futex window exactly 163.
              KLOCK-HELD-HIST  the timed holds' log2 histograms in the same reads: their counts summed within
                           [timed - cpus, timed] (a timed take is counted at its take and binned at its release; one
                           open a processor at most), and each class's longest hold below 2^(B + 1) for its highest
                           bucket B (39 the open top).
              KLOCK-HELD-INNER  /proc/pax-held's `klock-held walks path P copy U` and `klock-held segments n S
                           claim-dispatch C1 end-release C2` in every read: P + U and C1 + C2 each within the read's
                           held cycles, S within its timed takes; and, where every take is timed (`every 1`: the
                           ledger kind), S, P and U each above 0 at the probe's last read (with one take in 8 timed
                           the probe's few walks may all fall in untimed takes); `klock-held reads n N bytes B
                           writable W lookup L copy C`, `klock-held read-hist` and `klock-held return n R signal S
                           handback H release E` in every read: the histogram's counts N, W + L + C within the held
                           cycles, R within the segments and S + H + E within their end-release cycles.
              KLOCK-DETAIL-OFF  (every other kind whose probe reads /proc/pax-calls) a kernel without the detail: each
                           read of /proc/pax-calls missing and no walks, segments, reads or return line in
                           /proc/pax-held (the shipped and test builds are built without it).
  one, nosmp, cap1
              SMP-REFUSE   the faults the page tables refuse are refused still (kernel/vm runs a fault again only when
                           its page is present at routing and allows the access): a write to a read-only page, a
                           fetch from a page without PROT_EXEC and a read of the kernel's half each end the child in
                           its SIGSEGV handler (`refused yes status 0xb00`).
              KLOCK-HELD-FUTEX  (judged when the probe printed `SMP-FUTEX done` or a `futex-0` read) the futex
                           outcomes on /proc/pax-held's `klock-held futex` line between the probe's reads `futex-0`
                           and `futex-1`, over 100 wakes with no waiter, 50 waits whose word differs, 10 waits whose
                           absolute deadline has passed and 3 waits of 20 ms that time out: exactly wake0 100, wake 0,
                           woken 0, eagain 50, passed 10, parked 3, timedout 3, error 0, scanned 0.
              RET-FAST     (judged when the probe printed `SMP-RETFAST done` or a `ret-0` read) the return's fast way
                           (kernel/signal's `on_return` skips its walk while the running thread is untraced and its
                           return word and its process's read clear): /proc/pax-held's `klock-held ret-ways fast F
                           full W` (every return to ring 3 the walk was skipped for, and every one it ran for, summed
                           over the processors) between the probe's reads `ret-0` and `ret-1`, around 2,000 getppid
                           calls with nothing pending: F grown by at least 95% of the calls (the window's other
                           returns, its reads' calls and ticks, only add).
              RET-MASK     (judged when the probe printed `SMP-RETMASK done` or a `mask-0` read) a mask change with no
                           signal pending asks for no walk, and one that lets a pending signal through asks for it:
                           of 2,000 changing rt_sigprocmask calls with nothing pending F grown by at least 95%; and
                           20 signals raised while blocked, the thread's own (tgkill) and the process's (kill) in
                           turn, two calls made meanwhile so that a walk has found nothing and cleared the words,
                           each held back until the unblocking call and taken by the time that call has returned.
  cap2        SMP-DEAD     three exit_groups from a group's main thread with its siblings spinning, one on the
                           other processor that runs threads: status 0x700 each within 2 s, and none of the
                           group's threads current on any processor in ten looks after (kernel/sched's
                           `preempt` and `kick` switch a thread ended in place off, never queue it again).
  cap2, cap1  SMP-CAP      `pax.cpus=C` at -smp N: `active C`, `started N`, online and the mask C
                           processors; processors C and up on stage 1's idle line, never running a
                           worker and gaining no `user` tick (cap2's one SMP-RUN round).
  trace       SMP-TRACE-EXIT ten rounds, spinning and in a system-call loop in turn, of a traced group (TRACECLONE and
                           TRACEEXIT) whose second thread runs on another processor when its leader calls exit_group:
                           both threads' PTRACE_EVENT_EXIT stops (0x6057f) reported within 2 s; the thread then makes
                           no spin in the 20 ms after its stop is reported and is current on no processor (stopped
                           means stopped); both deaths (0x2500) within 2 s of the CONTs, then ECHILD. At two
                           processors or more the thread is seen on another processor before each exit (the case set
                           up). Bounded everywhere: a round that misses is named, its group SIGKILLed and reaped.
              SMP-TRACE-INT  nine PTRACE_INTERRUPTs of a seized tracee spinning on another processor: each a
                           PTRACE_EVENT_STOP (0x80057f), the tracee running again 20 ms after its CONT; under KVM 8 of 9
                           stopped within 2 ms (a tracee told nothing stops at its processor's next tick, 10 ms).
                           Not asked at one processor.
              SMP-STOPWRITE  24 rounds of SIGSTOP to a process writing a pipe a byte a call (20 us apart) on another
                           processor: a write already in progress when the stop comes completes (Linux allows it), and
                           the stop takes effect before ring 3, so at most one byte follows the stop, never two (the
                           rounds drained at once); none, and no ring-3 turn, once it has taken effect (the rounds
                           drained 50 ms on); each stop and continue reported (0x137f, 0xffff), the writer writing
                           again after SIGCONT. At two processors or more the writer is seen on another processor
                           before each stop (the case set up; looked for up to 2 s, the looks printed, a round never
                           set up named). mpx5-jobs' `SIGSTOP to it: it runs on` is this case,
                           met once in a while. Each drain ends when the pipe is empty or 200 ms on (pax#1015: under
                           TCG a reader and a writer of a byte a call can hand the kernel lock back and forth for
                           minutes); the drains that ended at the bound are counted, never red.
              SMP-STOPWRITE-BOUND  SMP-STOPWRITE's drain, the one its rounds use, run against a writer that keeps the
                           pipe full (up to 64 KiB a call, back to back; the two ask for processors 1 and 0, which
                           PAX does not yet honour, so where they run is read, not set): it must return by itself
                           within 1 s, its bytes, its time and the filler's bytes said. A drain that reads until the
                           pipe is empty does not return within 1 s here (the probe ends it after 5 s; it can come back
                           later, when the filler is off its processor long enough to let the pipe run empty): under
                           TCG a reader and a writer of a byte a call can hand the kernel lock back and forth for
                           minutes the same way (pax#1015). Not asked at one processor.
  build       SMP-BUILD    the census's pack fixture: one job and four jobs, three interleaved rounds, at
                           -smp 1 and -smp N; 15 pack/index pairs as the host oracle's; at -smp N the
                           gate `active N`, and with --scaling gate under KVM the four-job wall 1.6
                           times the one-job wall or less (minimum of three rounds each).
  The test build's kinds (tools/build-kernel --test-words: tests/mpx6-smp.d/testwords.lu in kernel/testwords' place;
  never a shipped kernel) and the shipped kernel's answer to the same words:
  end-nooff   SMP-END-NOOFF  `pax.cpus=4 pax.nopoweroff` at 4: root's power-off answered `poweroff: not done
                           (pax.nopoweroff, a test kernel)`, the stop line once between `PAX: the end:` and the end's
                           line, and every application processor halted with interrupts off in the kernel in the last
                           dump (the end's halt, not QEMU's power-off).
  panic       SMP-PANIC-STOP `pax.panictest=1` at 4, four spinners running: 3 s after CPU 0's ticks begin, op 3 to CPU 1,
                           which panics in its answer: the text `PANIC testwords: a test panic, cpu ` once; under KVM
                           no `cpus: cpu K did not stop for the panic` line and every processor halted with interrupts
                           off in the kernel in the last dump (printed under TCG).
  panic2      SMP-PANIC-TWO  `pax.panictest=2`: op 3 to CPUs 1 and 2 at once: the owner's text once and the second's
                           (`(a second panic, cpu K's first): testwords: a test panic`) once, each whole (texts, not
                           lines: kernel/panic's print token serializes them, but its wait is bounded). pax#594: the two
                           targets meet before either panics; one whose 1 s bound passes panics alone, says so, and is
                           red under KVM (printed under TCG). Given `pax.panicslow` (the start line says so), the
                           boot's `panicslow: cpu 1 busy` line must be there: the race forced, not `not forced`. The rest as
                           SMP-PANIC-STOP.
  panicbusy   MEM-PANIC-STOP (amendment 15) the test build given `pax.slowcall=500 pax.panicbusy=20` at 4: the busy
                           round (thread A busy under the kernel lock, interrupts off; thread B's munmap off it,
                           waiting on A), and 20 ms before A's call ends the test kernel names the request that waits
                           on A (`testwords: panicbusy: cpu A busy …; a request waits on it from cpu B; op 3 to cpu C`)
                           and sends op 3 to C, which panics: the panic's STOP reaches B inside its wait. Green: that
                           line, the test panic's text once, `panic: halt`, B not named late (`cpus: cpu B did not stop
                           for the panic`: its wait does not answer its own STOP), no second panic and no `did not
                           answer a shootdown` (a STOPPED target not counted as answered); A late is printed (it
                           answers when its call ends). Under KVM, no other processor late and every processor halted
                           with interrupts off in the last dump (printed under TCG). A line saying no op was sent is
                           red, not forced.
  testwords   SMP-TESTWORDS  the shipped kernel given `pax.nopoweroff pax.panictest=2`: each word ignored by name
                           (`testwords: W ignored (not a test kernel)`), root's power-off powers off (QEMU's status 0),
                           no PANIC, and neither `testwords.fire` nor `testwords.test_panic` in its ELF (the suite's
                           TESTWORDS-ELF also holds both present in the test build).
  leave       SMP-EXEC-LEAVE the test build given `pax.slowleave=MS` (`testwords: pax.slowleave=MS (a test kernel)…`):
                           an application processor that comes in from ring 3 with its thread ended in place gives the
                           lock back and holds MS ms before it switches that thread off (`testwords: a slow leave, cpu
                           K, slot S, tgid T`), what a host that has not run that processor does; one hold at least of a
                           thread with a tgid (one charged at its switch-off). The probe's `SMP-LEAVE KIND R status
                           S running M of 4` rounds: 4 leader-exit (the main thread exits alone, a sibling then calls
                           exit_group(10): 0xa00), 30 exec (a sibling execs a program that exits 9: 0x900), 5
                           exec-kill (the exec'd program killed by its own SIGKILL: 0x9), 20 exec-settle (at 2 on
                           past twenty until five have opened, sixty at most; 0x900, the main thread saying go once a
                           look shows it current on an application processor beside the exec'ing sibling: `waited-kb W
                           settled-kb S late-kb L settle-ms MS left K main-cpu C looks N main0 Z`, its looks before go
                           and those that found it on CPU 0),
                           `SMP-LEAVE done`; an `SMP-EXIT exec-child pid P` line for every exec; one hold at least;
                           each exec-settle round's settled MemFree (SMP-EXIT's settle) within 64 kB of its reading
                           500 ms on, with no thread of it still current, and where the main thread ran at the exec
                           and where its looks found it said; at 2, five rounds at least whose wait4 came back with the space the exec left still
                           held (the old leader held on the application processor), fewer a red of its own name,
                           NOT-FORCED; no PANIC (an exec'd leader
                           collected while an ended sibling still ran: `sched: no process area for slot`).
  share       SMP-SHARE    N + 1 threads of one process spin on the N processors that run threads, each counting its
                           own progress, three rounds of one second (`SMP-SHARE round R threads T processors N looks L
                           ms M`, a `thread I count C on K:LOOKS,…` line each, the looks after each 10 ms sleep:
                           samples at timer wakes, printed as such, never judged): each thread's part of a round's
                           progress against the fair 1/(N + 1), at least 0.85 of it under KVM with a host CPU for each
                           processor (printed elsewhere, as the CPU shares are); a thread with no progress red
                           anywhere; `SMP-SHARE done`.
  sigprompt   SIG-PROMPT   (the shipped kernel, at 4) a signal raised on one processor is taken by a thread running on
                           another at that thread's next return to ring 3, whatever the return's fast way skips: a
                           process of two threads, its main thread blocking SIGUSR2 and raising, its second
                           calling getppid in a loop or spinning in ring 3; 20 raises of each of a tgkill SIGUSR1
                           (the thread's own) and a kill SIGUSR2 (the process's, the second thread its only taker) at
                           each. Each taken (`taken no`: no handler within a second), by the second thread, as the
                           signal sent; in the loop at most 2 calls past the count read as the raise returned (`at H`
                           against `after A`: the handler runs at the next return, whatever the speed, so held under
                           TCG too); at the spinner within 1 ms of the raise (held where the timed bounds are);
                           `SMP-SIGPROMPT done samples 20 status 0x0`.

  wake (the test build, --lockled, at 4 and 16; pax#852: where a woken thread joins the queue, and how long a sleep is)
              SLEEP-TICKS  20 rounds, the machine idle, each a 1 ms nanosleep started just after CLOCK_MONOTONIC moved
                           (PAX's clock is the tick count): the tick boundaries it crossed, read from the same clock
                           (`SMP-WAKE sleep rounds 20 ticks 0:a 1:b 2:c 3+:d min M`). Green: the least is 1 (the first
                           tick after the deadline) and none is 0 (never short against the clock). 2 is the extra tick
                           kernel/user's sleep_until added.
              WAKE-DISPATCHES  2N spinners on the N processors (`SMP-WAKE spinners 2N started 2N processors N`), and two
                           watched threads in turn: a sleeper of 40 1 ms nanosleeps (wakes by a deadline) and a futex
                           waiter woken 20 times after it has waited 20 ms (`SMP-WAKE phase timeout|futex tid T …`). The
                           test kernel's line for each (`testwords: wake tid T timed W gap-sum S gap-max M gaps …`): a
                           gap is the dispatches anywhere between a timed wake and the woken thread's own run. Green:
                           every gap 0 or 1 in both phases (a woken thread taken by the next dispatch), at least 20 and
                           10 timed wakes seen; the tail puts about N dispatches ahead of it (the queued spinners). The
                           line's tail part (`tail L kernel K norate R short W burst X starved Y burst-us MIN-MAX
                           burst-only O none Z urgent-gap-max G`): the timed wakes that joined the tail and each reason
                           kernel/sched's `tail_why` named (a wake under every one that held), printed; when it is
                           there, timed = urgent + tail, no tail wake without a reason (none 0) and every urgent one
                           taken by the next dispatch (G at most 1), or red. Where timed bounds are not gated, a tail
                           wake whose one reason is its run before the wait (burst-only: the TSC's cycles, which run on
                           while the host does not run the processor) is printed: under KVM on more processors than
                           host CPUs up to a quarter of the phase's timed wakes; under TCG, whose TSC follows the
                           host's clock while it emulates (a 1 ms run is a short kernel path there), without a cap, as
                           long as some timed wake of the phase joined urgent. Every other reason (starved, a short
                           wait, a kernel thread, no TSC rate, none) stays red everywhere. Every wake boot says how many
                           the allowance absorbed (`TSC-only exemptions E (timeout a, futex b)`).
              URGENT-RESCHED  2N spinners; a pty's reader woken by 40 bytes from a writer that never blocks (`SMP-WAKE
                           phase pty tid T rounds 40 read R done yes`), every processor busy. Green: at least 20 urgent
                           wakes of the reader, as many RESCHEDs sent for it to busy processors (exactly one each), none
                           to an idle one (the scene keeps every processor busy). Without one the urgent reader waits
                           for some processor's tick.
              Every row of the kind is red without `SMP-WAKE done`, or with the kernel's bad lines.

  vforkexec (the shipped kernel, at 1, 2 and 16; pax#631)
              MEM-VFORK-EXEC  the probe (pid 1) with a second thread that maps and unmaps a page in a loop (its calls
                           take the space's mm word, off the kernel lock): 50 rounds, each a vfork child
                           (CLONE_VM|CLONE_VFORK) that execs `/bin/smpprobe noop` (exit 0) and its wait (`SMP-MEM
                           vforkexec round R pid P status S churn-ops C`), then `SMP-MEM vforkexec done rounds 50 ok K`:
                           50 of 50 ended with the child's exit 0. The boot's bound (tests/mpx6-smp, --bound) is the
                           row's own deadline: a boot that went quiet inside a round (the parent's word left held by an
                           exec on another processor: every processor stops) is this row's red, naming the round, not
                           a lost boot. At one processor the word cannot be met from another processor; the row is the
                           same there.
  clock (the shipped kernel, at 1, 4 and 16): the clock answer, clock_gettime, time and gettimeofday answered before
              the kernel lock when every target lies in one present, writable page of the caller's own
              (tests/mpx6-smp.d/clock-runtime.py names each row's rule): CLOCK-FAST-TAKEN, CLOCK-FAST-FORKED,
              CLOCK-FAST-AGREE, CLOCK-FAST-BACKED, CLOCK-FAST-COW, CLOCK-FAST-FILE, CLOCK-FAST-CROSS, CLOCK-FAST-REFUSE,
              CLOCK-FAST-MONO and (2 processors or more) CLOCK-FAST-UNMAP. Every row of the kind is red without `SMP-CLOCK done`, or
              with the kernel's bad lines. CLOCK-FAST-UNMAP runs on to its floors: where the timed bounds are printed,
              not gated, floors met past its 20 s bound are printed with each second's rounds; where they are gated,
              red. A stalled second and its 120 s cap are red on every accelerator.
  readoff (a staged test image, at 4 and 16): a file read answered with no kernel lock held, stopped inside itself while
              another processor changes what it reads (tests/mpx6-smp.d/readoff-runtime.py names each row's rule):
              READ-RACE-DUP, -GROW, -TRUNC, -CLOSE, -WRITE and -EXEC, READ-DRAIN and READ-SHORT-PROMISE. A boot that
              stops, or a kernel diagnostic, reddens the first row with no line.
  readfast (the same image, at 4 and 16, an ext2 volume at /dev/vda): the same rows on the kernel's own answer to
              pread64, held still inside itself, and READ-TAKEN, READ-SAME, READ-REFUSE, READ-RACE-UNMAP,
              READ-LATE-CLOSE, READ-LATE-OPEN, READ-RACE-DUE and READ-INODE-PUBLISH.
  every kind  SMP-KLOCK    no `PANIC klock: …` line (kernel/klock's checks; the door in `pax_interrupt`:
                           `klock: entered from ring 3 holding it`): red by that line verbatim, silent when green.
              SMP-DUP      no `PANIC sched: slot N running on two processors…` line (kernel/sched's `take_next`: a
                           slot the queue hands back that is RUNNING or still names a processor): red by
                           that line verbatim, silent when green.
              SMP-NOHEAP   no allocation on any processor, locked or not: every /proc/pax-cpus the boot printed
                           says `heap-started 0` (the kernel's heap was never started, so the runtime can allocate
                           nothing) and no `PANIC heap: …` line (an allocation anyway panics by name, `heap: alloc
                           before heap.start`). Red by that line verbatim, or by a read that says otherwise or
                           nothing; green when a read was printed, silent when none was.
              SMP-PIN      kernel threads run on CPU 0 alone: in every /proc/pax-cpus the boot printed, each
                           application processor's `runs` line says `kthreads 0`. Red naming the processor and
                           its count (or a `runs` line with no count); green when an application processor ran
                           threads; silent when none did.
              SMP-PARK     kmain_console's own check of exec's parked-space table: `sched: parked spaces: 2 held
                           parked at once, 0 left once let go`; red on another count or the table's PANIC.

  px166 (stage 3a, unit 1): the test build's lockled counts every kernel/sync word's acquisitions per processor and,
  with `pax.smpdebug`, checks their ranks (tests/mpx6-smp.d/lockled.lu; kernel/sync's hooks by
  tests/mpx6-smp.d/ledger.patch). /proc/pax-klock gains `lock-ranks checked|off` and a line per word and processor
  that took it: `lock WORD cpu C took N gave G contended K spin S hold H longest L`. --lockled (the suite's, for the
  test-built kinds, whose boots all have `pax.smpdebug`) asks these:
  end-nooff, panic, panic2, leave, ledger, panicbusy (--lockled)
              LOCK-RANK-CLEAN  `testwords: pax.smpdebug (a test kernel): lock-ranks checked` at the start, and no
                           `testwords: LOCK-RANK …` line: no word taken out of rank anywhere in the boot.
              SMP-RECORD-TAIL  (at 2 processors or more, once the boot printed the bring-up's `cpus: application
                           processors idle` line) the test build's record is a page longer than the shipped one
                           (tests/mpx6-smp.d/record-tail.patch), so each application processor's record spans two pages:
                           each processor stores its index in its record's last word at its entry (pax_ap_main) and
                           the boot processor's private-state check reads every one back: `cpus: record tails: K of M
                           read back, each its processor's index, at byte B of records of P pages`, once, with M the
                           processors less one, K = M, B past the first page and P 2 or more. With a record mapped in
                           fewer pages than it needs, the first processor's store faults and the line never comes.
  ledger      KLOCK-HELD-LEDGER  (`pax.heldevery=1`: every take timed) the held counter read beside each ledger read
                           (`SMP-HELD ledger-0`, `ledger-1`, each read before either is printed, the TSC over the
                           pair said by `SMP-LEDGER pair R cycles P`) against the ledger over the window: (a) each
                           processor's takes within 8 of its fresh acquisitions; (b) its held cycles at least the
                           ledger's hold cycles less read 0's pair and 2 ms, and at most them plus 20,000 cycles a take
                           plus read 1's pair and 2 ms (the counter's hold runs from the claim to after the release
                           store, the ledger's inside both; the two windows differ by the holds closed inside a pair,
                           which fit in it; that allowance a timed bound, printed where the run is not timed: TCG took
                           22,600-30,400 a take), and the processors' held cycles together within the window, read 1's
                           pair and 1% beside (one holder at a time, on every accelerator); (c) by class
                           over the processors, the ledger's takes of each class's keys (a call by its number, a trap
                           and `ktrap` fault, vector 32 and `test` tick, any other vector interrupt, `other` other)
                           at least the counter's, less 8 + 2 a processor, and the excess summed over the classes the
                           counter's retakes within 8 + 2 a processor (the ledger keys a retake by its call); (d) each
                           processor's inner waits each at most its held cycles plus 2 ms.
  ledger (--lockled)
              KLOCK-LEDGER (d) at each read, `lock-ranks checked` and every word given back as often as taken on every
                           processor (the reader holds the kernel lock, and every word is taken inside it; since stage
                           3a's second unit shoot, frames and the mm class are taken off it too, so one held on a
                           processor at a read, taken once more than given, is said, not red).
              LOCK-WAIT    each word over the window: its spin summed over the processors against the wall, its
                           contended acquisitions and its takes (printed, never gated here). Stage 3a's second unit:
                           contended is a take whose first look found the word held or whose first exchange failed,
                           slow one over 10,000 cycles with neither (the host's, not a wait), both printed with the
                           word's longest single wait since the boot and its processor, from `lockall` lines (each
                           word summed over the processors, ahead of the per-processor lines); KLOCK-WAIT adds the
                           kernel lock's longest single wait where the cpu lines carry it.
  rank        LOCK-RANK    the test build given `pax.smpdebug pax.rankflip` at 2: CPU 0's tick takes console and then
                           net once, out of order; the next fresh take of the kernel lock says `testwords: LOCK-RANK
                           cpu 0 took net (rank 15) holding console (rank 20)` and panics (`PANIC lock rank: …`), and
                           no other bad line; both words' start lines said.

  Stage 3a, unit 2 (the memory calls off the kernel lock):
  ledger      MM-OFF-KLOCK munmap's (`sys:11`) share of the kernel lock's hold cycles over the window, against 0.05: the
                           split's prediction, falsified at its first readings (0.09-0.10), printed as a named miss
                           (`MISS MM-OFF-KLOCK`, never red).
              MM-MUNMAP-HOLD  munmap's kernel lock time a call, three getpid holds at most (the worker's eight getpid
                           calls to each munmap count the calls; gated where the timed bounds are), at 2 and 4.
              MM-KLOCK-USE the processors' holds over the window's wall under 0.35 at 2; printed at 4.
  build       MM-BUILD-USE the kernel lock's use over the most jobs' batches against the split's prediction (0.15-0.35,
                           falsified over 0.5): printed, as a named miss (`MISS MM-BUILD-USE`) when over it; LOCK-WAIT
                           over those batches with the mm class's holds by call and the mean mmap hold, printed.
              MM-OFF-KLOCK on the test kernel (SMP_BUILD_KERNEL=test), brk (`sys:12`) and mmap (`sys:9`) together under
                           0.05 of the hold cycles at the most jobs; on the shipped kernel's build, not asked.
  remap (--lockled; a dedicated test build, 4 processors)
              MM-MREMAP-OFFLOCK  the right space word at every stage; locked record and borrower controls.
              MEM-MREMAP-WORK  bounded slot scans, sparse leaf visits and a seeded old-walk oracle.
              MEM-MREMAP-MOVE  completed remote requests, original bytes, permissions, rollback and frame balance.
              MEM-MREMAP-RACES  a fault, unmap, fork and exec actually waiting for the mover, plus a retired waiter.
  memory (--lockled; the test build, `pax.smpdebug`, at 2 and 16)
              MEM-FRAMES-EXACT  (with the test build's frames audit, /proc/pax-frames, read halfway through the churn:
                           every user leaf's frame marked used in kernel/frames, none in two leaves but a file's or a
                           copy-on-write one's, none outside the frames' span) churners (a process a processor, every
                           second one with a second thread) map, unmap,
                           protect and move the break for 2 s, stamping every page and checking the stamps before each
                           unmap: free memory settled after the churn exactly what it was before, every churner line
                           said, no stamp of another found, no call failed.
              MEM-BRK-ONE  two threads racing brk: every page under the final break read and written, the page above it
                           faults, free memory after the racing process exactly what it was before.
              STACK-SMP-ONCE  (px203) a thread a processor, released at once, each writing its index at its own
                           offset in each of 64 pages of the main stack's reach none has touched (a page promised at
                           exec, backed at its first touch): every page holds every thread's mark (a page backed twice
                           loses one), and MemFree and the promise (MemFree - MemAvailable) fell by exactly 64 pages
                           each, read with every thread alive.
              MEM-TLB      64 rounds of a reader loading a page while its sibling unmaps it and then says so: the reader's
                           next load faults in every round (no stale read), and none times out.
              MM-ENTRY-OFFLOCK  the memory calls' entries spin for their space's mm word under the kernel lock under
                           1% of the churn's window (`mmspin mem`), their waits off the lock (`mmoff`) and the spin by
                           the waiter's call printed; in the build printed, not gated.
              MEM-CONVOY   one thread's eager 64 MiB mmap while its sibling calls brk: the mmap's time, the sibling's
                           wait against it, and the longest kernel lock wait in the convoy's window (since the boot on a
                           kernel without `longest since-read`) (printed; red only when its line is missing or the mmap
                           failed).
              MEM-SHOOT-BATCH  one munmap of 1024 present pages with a sibling on another processor: at most four
                           shootdown requests, one per 256-page chunk. Reads 7 and 8 must bracket the call, with positive
                           matching request/release deltas. Missing, repeated or malformed evidence is red.
              MEM-END      the end asked while another process's two threads unmap pages: every application processor
                           stopped for the end and no bad line.
              LOCK-WAIT, KLOCK-WAIT  the churn's window, printed, with the longest single wait against the prediction for
                           the head (5 ms at 2, 50 ms at 16; the kernel lock's, plus 1 ms).
              MEM-SHOOT-BUSY  (amendment 2) the boot given `pax.slowcall=2500`: thread B unmaps 4096 pages off the
                           kernel lock; thread A, on another processor, enters getppid with the probe's mark 1 ms after B
                           begins and busy-waits 2500 ms under the kernel lock, interrupts off. B's shootdowns wait for A
                           past the bound (4 * 10^9 TSC cycles, 1 s at 4 GHz): no panic, B's munmap returns, and the
                           kernel says `tlb: a shootdown waited C cycles for cpu A, busy under the kernel lock`. Red on a
                           panic (the head before the fix), and when the case was not forced (A and B on one processor,
                           A's call or B's munmap under the bound's cycles at the probe's rate).
              MEM-VFORK    (§4) a vfork child, on a stack of its own, moves the break 200 times (16 pages each, written
                           and read back) while its parent's other thread maps and unmaps: every round read back, and the
                           sibling made calls meanwhile. The child takes its parent's word; a wrong word writes page
                           tables holding no word recorded for the space, kind 5, red at LOCK-RANK-CLEAN.
              MM-MIDCALL-OFFLOCK  fault + exec + other mmspin under the kernel lock, strictly under 1% of the
                           bracketed window in unforced memory and the explicitly requested instrumented build.
                           Memory-call entry spin is excluded; forced memory prints the measurement. Missing,
                           duplicate or regressed counters and incomplete build windows are red.
              MM-ENTRY-ROUNDS  (amendment 13) the round each memory call entry was served at over the churn (its
                           waiter reserves the word's next entry under the kernel lock): red without the forcing words
                           when 1% or more of the entries that waited reached round 4 (served there, or fell back), or at
                           2 on any fallback; printed with them; the tries after a wait not served, the deferrals to a
                           reservation and the stale reservations healed printed.
              MEM-VFORK-WAIT  (amendment 12, a guard) six rounds or more, each a vfork child mapping and unmapping through its
                           parent's group's end while a sibling's brk holds the parent's word (the group ended by another
                           sibling, or in odd rounds by the holder straight after a grow, each timed from the child's
                           start): every child finishes (one that never started is named so), no
                           call fails, no fault; with `pax.entrygap` (the memory image) at least one child's wait off the
                           kernel lock ends at its own word (`mmoff ... moved`). Whether a round hits that window is the
                           scheduling of the host, so the probe looks at the count after its sixth round and goes on, a
                           round at a time, while it is 0 and nothing failed, to 24 at most: then not forced. Judged at 4
                           and 16 and at 2 under KVM, printed at 2 under TCG (two processors: whether the group's end
                           lands inside a wait is the scheduler's there; under KVM it is hit every time); printed in
                           memplain, which has no gap and stays at six rounds.
              MEM-EXEC-WAIT  (amendment 12, a guard) six rounds or more, each a sibling's exec (`move_area`) while another
                           sibling's entries wait off the kernel lock behind a brk: every exec runs (status 9, the child's
                           line), no fault; with `pax.entrygap` at least one waiter is refused after its wait (`refused`),
                           else not forced. At 4 and 16, after six clean misses, the probe starts another round only while
                           the extra 15 seconds have not elapsed and nothing has failed. A started round finishes.
                           Printed at 2 with its reason (the split exec gives its
                           space's word back before it builds and takes it again only to publish, in the same kernel
                           lock hold, so at two processors no waiter can be inside a wait off the lock when the exec ends
                           it); printed in memplain. Red by a kernel fault under the pollarea plant
                           (amendment 11's poll of the area's word).
              MEM-RESTART  (stage 3a.3) the shared pre-effect retry (kernel/sched's `mm_restart`): a
                           regular file read a byte at a time into a shared buffer and stat'd, opened and closed, and a
                           directory listed from its start, each call waiting off the kernel lock behind a sibling's brk
                           while the group ends (even rounds) or a sibling execs (odd rounds). The test build's witness
                           (`mmrestart waits W refused R stale S`): at each retake after a wait, a caller whose identity no
                           longer holds (refused there, before any effect), and at each try after a wait, one made with
                           an identity that no longer held (the check skipped). In a correct kernel the retry's check
                           after each wait refuses a lost identity before any try, so a stale try is 0 by construction;
                           a try at round 2 or later with a lost identity is the skipped check's own signature, whether
                           or not kernel/sched's try then refuses the caller (it does refuse one ended in place, so the
                           count is of tries, not of words taken). Red: any stale try in the boot; a byte
                           consumed and not delivered or delivered twice, out of order; another descriptor number; a
                           listing that differs; a failed call; a round that neither ended nor exec'd; a class of call
                           not made; with `pax.entrygap` (the step's own arm), no caller refused after a wait (not
                           forced), judged at 4 and 16, printed at 2 with its reason (the group's end and the exec each
                           need a third processor while the holder holds the word and the caller waits); printed in
                           memplain. Six rounds; at 4, two to 24, stopped by a refusal. A forced boot at 4 or 16
                           instead goes on after six clean misses while 15 seconds of guest time have not elapsed
                           (at 4 it still stops at a refusal from round 2); a started round finishes, and nothing is
                           retried after a failure.
              MEM-PTY-RUNS  a pty's bytes moved in runs (kernel/console, one take of the space's mm word a run): every
                           case of the probe's `ptyrun` step ok (OQ's, IQ's and the slave's ring's runs across their
                           frames' edges and their ends, byte for byte; a buffer with a PROT_NONE page refused whole,
                           -EFAULT and nothing moved, read and write; a zero-length call; ONLCR at a run's first and last
                           byte and at the last byte of room; a ^C in the middle of a master's write); not timed.
              MM-SPIN-UNDER-KLOCK  (pax#850) the copy convoy: thread A maps and unmaps 32 MiB for at least 1.5 s and four rounds
                           (12 s limit, each call holding
                           its space's mm word off the kernel lock) while its sibling B copies to and from its own memory
                           (clock_gettime, gettimeofday, a pipe's write and read, poll, a pty master's ioctl(FIONREAD),
                           a zero nanosleep); the mm class's contended takes between reads 11 and 12 (every mm take is
                           made under the kernel lock, so each is a wait for a busy word with it held): red on any, and
                           when not forced (A under 4 maps, a kind of copy never made, A and B never seen apart); not
                           asked at 1.
              KLOCK-OVERTAKES  (pax#851) a getppid thread a processor for 2 s: the most fresh acquisitions of the kernel
                           lock others made while one entry waited (the test build's `klock-overtakes`, since the boot), N - 1
                           at most (entries a fair lock passed over, their processor gone past its hand-off bound, printed
                           apart, and never more of them than turns passed over); judged at 16, printed at 2 and 4; red
                           when not forced (no call, under N / 2 threads seen running halfway).
              KLOCK-WAIT-COUNT  A's slow call (`pax.slowcall`) holds the kernel lock while B calls getpid back to back
                           on another processor: B's processor's klock-wait rises by the call's length (D - 20 ms
                           to D + 20 ms + D / 50; KVM), its klock-waits by one at least, its klock-free by D / 100 at
                           most; red when not forced (A and B not seen apart, a call under 1 s).
              KLOCK-FREE-COUNT  20 rounds in which the test kernel (`pax.turnstall=S`) holds the next turn's waiter S
                           cycles in its spin as A's slow call ends: A's processor finds the lock free min(S, P) cycles a
                           round (P the kernel's pass-over bound), half to that plus 5 us (judged at 2 under KVM,
                           printed at 4 and 16), never more free than waited.
              SHOOT-EXPOSURE  (amendment 2, printed; also in the ledger kind) per window, the longest kernel lock hold
                           of a key other than the memory calls (sys:9, 10, 11, 12, 25, 26, 28), kmain's first and the
                           known hold, against the shootdown wait's 1 s bound: what an off-lock shootdown can wait for.

Every kind, where the boot read /proc/pax-cpus:
  SMP-PAGE     no read of /proc/pax-cpus ran out of its page: no read the probe copied (`SMP-PROC TAG begin` …
               `end`) ends `more N` (kernel/procfs's count of the processors' lines it could not hold), and the
               probe said `SMP-PAGE more N bytes B last cpu K` of none of its own parsed reads. Red by name, so
               that the rows that read every processor's line are seen to judge the page, not the kernel.

A row prints `PASS ROW tag: …` or `FAIL ROW tag: …`, a row this boot does not ask `NOT-ASKED ROW
tag: …`, and what a red row found beyond its first reason `INFO ROW tag: …`. Exit 1 if any row failed. pickdeaf alone may
print `NO-READING ROW tag: …` (the forcing word fired outside the call it judges); so may placework, pickwork, pickclash and picksame (no counter line read in the probe's window): neither a pass nor a red, exit 3.
"""
import argparse
import json
import pathlib
import re
import runpy
import subprocess
import sys

sys.dont_write_bytecode = True
KERNEL = 0xffffffff80000000
STOP_LINE = 'cpus: {n} application processors stopped for the end'
BATCH_PAGES = 1024
BATCH_CHUNK = 256
BATCH_LIMIT = (BATCH_PAGES + BATCH_CHUNK - 1) // BATCH_CHUNK
SMPDEBUG_LINE = 'testwords: pax.smpdebug (a test kernel): lock-ranks checked'  # px166 (stage 3a, unit 1)
BAD = re.compile(r'^(PANIC .*|cpus: cpu \d+ stopped.*|.*running on two processors.*|.*did not answer a shootdown.*|'
                 r'user: \S+ pid \d+ killed: (?!SIGKILL|SIGTERM).*)$', re.M)
ROWS = ['SMP-ACTIVE', 'SMP-RUN', 'SMP-TLB', 'SMP-SIGNAL', 'SMP-EXIT', 'SMP-WAIT', 'SMP-LOCK', 'SMP-END', 'SMP-NOSMP',
        'SMP-ONE', 'SMP-CAP', 'SMP-DEAD', 'SMP-PARK', 'SMP-END-NOOFF', 'SMP-PANIC-STOP', 'SMP-PANIC-TWO',
        'SMP-TESTWORDS', 'SMP-REFUSE', 'SMP-BUILD', 'SMP-TRACE-EXIT', 'SMP-TRACE-INT', 'SMP-STOPWRITE',
        'SMP-STOPWRITE-BOUND', 'SMP-EXEC-LEAVE', 'SMP-SHARE', 'KLOCK-LEDGER', 'KLOCK-WAIT', 'KLOCK-HOLDS', 'SMP-BUILD-COST', 'LOCK-RANK',
        'LOCK-RANK-CLEAN', 'SMP-RECORD-TAIL', 'LOCK-WAIT', 'MM-OFF-KLOCK', 'MEM-FRAMES-EXACT', 'MEM-BRK-ONE', 'MEM-TLB', 'MEM-CONVOY',
        'MEM-END', 'MEM-SHOOT-BUSY', 'SHOOT-EXPOSURE', 'MEM-VFORK', 'MEM-VFORK-EXEC', 'MM-MUNMAP-HOLD',
        'MM-KLOCK-USE', 'MM-BUILD-USE', 'MM-ENTRY-OFFLOCK', 'MEM-VFORK-WAIT', 'MEM-EXEC-WAIT', 'MEM-RESTART',
        'MM-ENTRY-ROUNDS', 'MEM-PANIC-STOP', 'MEM-PTY-RUNS', 'SMP-SIGNAL-LATE', 'SMP-STOP-SEAM', 'SMP-STOP-CONT', 'SMP-STOP-TTY',
        'MEM-SHOOT-BATCH', 'MM-MIDCALL-OFFLOCK', 'MEM-EXEC-SIGNATURE', 'MEM-EXEC-OVERLAP', 'MEM-EXEC-DEATH', 'MEM-EXEC-ARG-FAIL', 'MEM-EXEC-SPACE', 'MM-EXEC-OFFLOCK', 'MEM-OWNCALL-COPY', 'MM-OWNCALL-OFFLOCK', 'MEM-OWNCALL-ENDED', 'STACK-SMP-ONCE',
        'MM-SPIN-UNDER-KLOCK', 'KLOCK-OVERTAKES', 'KLOCK-WAIT-COUNT', 'KLOCK-FREE-COUNT', 'KLOCK-WAIT-ZERO',
        'KLOCK-WAIT-SAMPLE',
        'KLOCK-HELD-SAMPLE', 'KLOCK-HELD-LEDGER', 'KLOCK-HELD-FUTEX', 'KLOCK-HELD-CALLS', 'KLOCK-HELD-HIST',
        'KLOCK-HELD-INNER', 'KLOCK-DETAIL-OFF', 'RET-FAST', 'RET-MASK', 'SIG-PROMPT',
        'SLEEP-TICKS', 'WAKE-DISPATCHES', 'URGENT-RESCHED',
        'MEM-PICK-ANSWER', 'MEM-PICK-ANSWER-TCG', 'MEM-PLACE-WORK', 'MEM-PLACE-WORK-TCG', 'MEM-PICK-WORK', 'MEM-PICK-WORK-TCG',
        'MEM-PICK-SAME', 'MEM-PICK-SAME-TCG', 'MEM-PICK-CLASH', 'MM-EXIT-OFFLOCK', 'MEM-EXIT-CTID', 'MEM-EXIT-RACE',
        'MM-MREMAP-OFFLOCK', 'MEM-MREMAP-WORK', 'MEM-MREMAP-MOVE', 'MEM-MREMAP-RACES', 'MEM-RSS-CHECK',
        'TSC-AFTER', 'TSC-AFTER-FALLBACK', 'STACK-GIVE', 'WAIT-NOTICE',
        'WAITID-NOTICE', 'TRACE-NOTICE-PROC', 'TRACE-NOTICE-THREAD', 'TRACE-NOTICE-BLOCK', 'NOTICE-HEIR', 'NOTICE-PROMPT',
        'ZERO-MMAP', 'ZERO-BRK', 'ZERO-STACK', 'ZERO-BSS', 'ZERO-REUSE', 'ZERO-DONTNEED', 'ZERO-TABLES',
        'CLOCK-FAST-TAKEN', 'CLOCK-FAST-FORKED', 'CLOCK-FAST-AGREE', 'CLOCK-FAST-BACKED', 'CLOCK-FAST-COW',
        'CLOCK-FAST-FILE', 'CLOCK-FAST-CROSS', 'CLOCK-FAST-REFUSE', 'CLOCK-FAST-MONO', 'CLOCK-FAST-UNMAP',
        'READ-RACE-DUP', 'READ-RACE-GROW', 'READ-RACE-TRUNC', 'READ-RACE-CLOSE', 'READ-RACE-WRITE', 'READ-DRAIN',
        'READ-SHORT-PROMISE', 'READ-RACE-EXEC', 'READ-TAKEN', 'READ-SAME', 'READ-REFUSE', 'READ-RACE-UNMAP',
        'READ-LATE-CLOSE', 'READ-LATE-OPEN', 'READ-RACE-DUE', 'READ-INODE-PUBLISH', 'PAIR-MIX']

# MEM-RSS-CHECK (the rsscheck kind): the probe's steps in order (rss-probe.h), the test kernel's word line, and the
# least comparisons (the threads step alone makes 1,000 munmaps) and frees (six children's spaces) a green boot shows
RSS_STEPS = ['eager', 'lazy', 'brk', 'fixed', 'madvise', 'stack', 'mremap', 'prot', 'file', 'truncate', 'vfork-exec',
             'exec', 'shared', 'fork', 'settid', 'threads', 'procfs']
RSS_WORD = 'testwords: pax.rsscheck (a test kernel): every resident count read is compared with the page walk'
RSS_MIN_CMP = 1000
RSS_MIN_FREES = 6
# TSC-AFTER and TSC-AFTER-FALLBACK (the tscwait kind's two boots): the test kernel's word line, the probe's waits
# (four workers of 500), and the bound on answers a tick after the clock's: 2% of the calls (the margin, the rate's
# error and the clock read inside the call make a TSC answer later only when a deadline falls within some
# microseconds after a boundary: about 0.1% of a 10 ms tick, more under an emulator)
TSC_WORD = "testwords: pax.tscafter (a test kernel): each relative wait's tick reckoned by the clock and by the TSC, compared"
TSC_WORKERS = 4
TSC_WAITS = 500
TSC_LATE_PER_MILLE = 20
# STACK-GIVE (the stackgive kind, pax#1109): the probe's shapes (stack-probe.h), their rounds, and the least forced cases
# in each; and the shipped guard's panic, a part of its line (a processor's number follows it)
SG_SHAPES = ['block', 'tick', 'exit', 'die', 'end']
SG_ROUNDS = 40
SG_FORCED = 20
SG_GUARD = "klock: given back on another thread's stack"
# WAIT-NOTICE (the exitnotice kind, pax#1112): the probe's rounds (notice-probe.h) and the least that must have been forced
NT_ROUNDS = {'one': 5, 'two': 30}
NT_FORCED = 20
# the same kind's rows for everyone else a child's end is told to: the probe's word for each, and its rounds
NX_ROWS = {'waitid': 'WAITID-NOTICE', 'proc': 'TRACE-NOTICE-PROC', 'thread': 'TRACE-NOTICE-THREAD', 'block': 'TRACE-NOTICE-BLOCK',
           'heir': 'NOTICE-HEIR'}
NX_ROUNDS = {'one': 3, 'two': 25}
# NOTICE-PROMPT (`EXIT-PROMPT` lines): the rounds of each shape, how many must be forced, and the returns whose look for work
# was skipped that show the kernel remembered "nothing to take" (a held thread's 200 ms are 20 ticks of a spinning parent)
NP_ROUNDS, NP_FORCED = 15, 10
NP_SKIPPED = {'calls': 200, 'spins': 10}
# SMP-PAT (the pat kind): the test kernel's word line, and the PAT a processor has at power-on (Intel SDM vol. 3A, the
# page attribute table), which the word gives processor 1: its entry 5 is write-through, not write-combining
PAT_POWER_ON = '0x0007040600070406'
PAT_WORD = f'testwords: pax.patwrong (a test kernel): cpu 1 given pat {PAT_POWER_ON} before it checks its own'
# The ZERO-* rows (the zerocheck kind, at 1 and at 16 processors): the test kernel's word line; each probe step's row,
# the least pages every worker reads in it (zero-probe.h; the bss step's the image's bss, about 49 pages, of which 32
# wanted) and the zeroing sites whose fill its pages had; each site's least fills a green boot shows, a worker's share
# times the workers plus a floor, so no row passes with its sites' fill unseen; and the least page tables read (a
# space's own are at least seven: its PML4 and three for the text and three for the stack), so no row passes on a handful
ZERO_WORD = ('testwords: pax.zerocheck (a test kernel): every page zeroed for a process first filled with 0x5a, '
             'every new page table read')
ZERO_SITES = {'vm': (500, 0), 'madvise': (16, 0), 'exec': (32, 0), 'load': (0, 32), 'stack': (64, 0), 'table': (4, 16)}
ZERO_STEPS = {'bss': ('ZERO-BSS', 32, ('exec', 'load')), 'stack': ('ZERO-STACK', 64, ('stack',)),
              'mmap': ('ZERO-MMAP', 486, ('vm',)), 'brk': ('ZERO-BRK', 80, ('vm',)), 'reuse': ('ZERO-REUSE', 256, ('vm',)),
              'dontneed': ('ZERO-DONTNEED', 16, ('madvise',))}
ZERO_TABLES_EACH, ZERO_TABLES_FLOOR = 4, 16

ap = argparse.ArgumentParser()
ap.add_argument('serial')
ap.add_argument('--kind', required=True, choices=('rows', 'stress', 'end-halt', 'end-poweroff', 'end-reboot', 'nosmp',
                                                  'one', 'detail', 'cap2', 'cap1', 'build', 'end-nooff', 'panic', 'panic2',
                                                  'testwords', 'trace', 'leave', 'share', 'ledger', 'build-cost',
                                                  'rank', 'memory', 'panicbusy', 'stop-plain', 'stop-late', 'stackgive', 'exitnotice',
                                                  'vforkexec', 'execspace', 'owncall', 'wake', 'sigprompt', 'pickdeaf', 'placework', 'pickwork', 'pickclash', 'picksame', 'exitoff', 'futexoff', 'remap', 'rsscheck', 'tscwait', 'tscfallback', 'zerocheck', 'pat', 'text', 'acct', 'rp3b', 'clock', 'readoff', 'readfast'))
ap.add_argument('--lockled', action='store_true',
                help='a test build with lockled and `pax.smpdebug` (LOCK-RANK-CLEAN; in the ledger kind (d), LOCK-WAIT)')
ap.add_argument('--midcall', action='store_true', help='require strict midcall accounting for the instrumented four-job build')
ap.add_argument('--smp', required=True, type=int)
ap.add_argument('--cap', type=int)
ap.add_argument('--boot', type=int)
ap.add_argument('--scaling', default='report', choices=('gate', 'report'))
ap.add_argument('--qemu-status', type=int)
ap.add_argument('--halted', type=int, default=1, choices=(0, 1),
                help='pax#631: 0 when the boot did not halt within its bound (the vforkexec kind\'s row names it)')
ap.add_argument('--bound', type=int, help='pax#631: the boot\'s bound in seconds, the vforkexec row\'s deadline')
ap.add_argument('--host-cpus', type=int, default=0, help='the host CPUs the boot had (0: not said)')
ap.add_argument('--expected')
ap.add_argument('--elf')
ap.add_argument('--symbols', help='`nm -S` output in a file, in place of --elf (rows-selftest)')
a = ap.parse_args()

N = a.smp
text = pathlib.Path(a.serial).read_text(errors='replace').replace('\r', '')
tag = f'smp={N}' + (f' cap={a.cap}' if a.cap else '') + (f' boot={a.boot}' if a.boot is not None else '') + \
    ('' if a.kind in ('rows', 'stress', 'build', 'build-cost') else f' {a.kind}')
red = []
unread = []


def fail(row, why, info=()):
    print(f'FAIL {row} {tag}: {why}')
    for x in info:
        print(f'INFO {row} {tag}: {x}')
    red.append(row)


def ok(row, what):
    print(f'PASS {row} {tag}: {what}')


def missed(row, what):
    # stage 3a, unit 2: a prediction its readings falsified, kept in sight under its row's name: printed, never red
    print(f'MISS {row} {tag}: {what}')


def no_reading(row, what):
    # a boot that cannot be read for its row (pax#767's misfire): neither PASS nor FAIL, and the suite exits 3 (not 0, not 1)
    print(f'NO-READING {row} {tag}: {what}')
    unread.append(row)


def futex_rows():
    # what names a private futex, and the count of its waiters
    module_rows('fkey-runtime.py', 'fcount-runtime.py')


def module_rows(*modules):
    for module in modules:
        lib = runpy.run_path(str(pathlib.Path(__file__).with_name(module)))
        for row, why in lib['evaluate'](text).items():
            if a.halted == 0 or bad_lines():
                why.append('timeout or unexpected kernel diagnostic')
            say(row, why, [lib['info'](text)])


def not_asked(rows, why):
    for r in rows:
        print(f'NOT-ASKED {r} {tag}: {why}')


def accel():
    p = pathlib.Path(f'{a.serial}.meta')
    m = re.search(r'^accel: (\w+)', p.read_text(errors='replace'), re.M) if p.exists() else None
    return m[1] if m else ''


KVM = accel() == 'kvm'
TIMED = KVM and (a.host_cpus == 0 or N <= a.host_cpus)
UNTIMED = '' if TIMED else (f'timed bounds printed, not gated: {N} processors on {a.host_cpus} host CPUs' if KVM else
                               f'timed bounds printed, not gated: {accel() or "no accelerator said"}')
# The CPU shares (SMP-RUN's each worker 0.8 of the lone, SMP-WAIT's children 0.8 of their work) are held where the
# timed bounds are: fixed work's CPU time is the processor's speed, and under TCG the guest's TSC follows the host's clock.
SHARES = '' if TIMED else (f'kvm: not gated: {N} processors on {a.host_cpus} host CPUs' if KVM else
                           f'{accel() or "no accelerator said"}: not gated: CPU time of fixed work follows the host\'s speed under TCG')
# every run says its accelerator and the host's processors (--host-cpus: the take's nproc; 0 when not given)
print(f'INFO SMP-HOST {tag}: accel {accel() or "not said"}, {a.host_cpus or "unknown"} host CPUs for {N} processors; '
      f'timed bounds and CPU shares {"gated" if TIMED else "printed, not gated"}')


# --- the probe's lines and /proc/pax-cpus ------------------------------------------------------
def lines(prefix):
    return re.findall(rf'^{prefix} (.*)$', text, re.M)


def proc(tagname):
    m = re.search(rf'^SMP-PROC {tagname} begin\n(.*?)^SMP-PROC {tagname} end$', text, re.M | re.S)
    if not m:
        return None
    body = m[1]
    head = {}
    for key in ('available', 'active', 'started', 'idle'):
        mm = re.search(rf'^{key} (\d+)$', body, re.M)
        head[key] = int(mm[1]) if mm else None
    cpus = {}
    for mm in re.finditer(r'^cpu (\d+) apic (\d+) (boot|runs|idle|stopped|never entered|parked)(.*)$', body, re.M):
        rest = mm[4]
        cur = re.search(r'\bcurrent (pid (\d+)|idle|kernel)\b', rest)
        words = {k: int(v) for k, v in
                 re.findall(r'\b(ticks|user|resched|kthreads|tlb|wakes|nmis|klock-waits|klock-wait|klock-free|klock-timed) (\d+)\b',
                            rest)}
        cpus[int(mm[1])] = dict(state=mm[3], cur=(int(cur[2]) if cur and cur[2] else (cur[1] if cur else None)),
                                words=words)
    head['cpus'] = cpus
    # the kernel lock's pass-overs since the boot and its pass-over bound in cycles (None: no such line)
    mm = re.search(r'^klock passovers (\d+) pass-cycles (\d+)$', body, re.M)
    head['passovers'], head['passcycles'] = (int(mm[1]), int(mm[2])) if mm else (None, None)
    # the wait counters' sample: one waited entry in E timed (None: no such line)
    mm = re.search(r'^klock wait-every (\d+)$', body, re.M)
    head['wevery'] = int(mm[1]) if mm else None
    return head


KLOCK_WORDS = ('klock-wait', 'klock-free', 'klock-waits')


def locks(tagname):
    """The probe's read of /proc/pax-held beside its read `tagname` of /proc/pax-cpus (`SMP-LOCKS <tag>`): each
    processor line's wait counters for the kernel lock, {cpu: {word: count}}; {} when there is no such read."""
    m = re.search(rf'^SMP-LOCKS {tagname} begin\n(.*?)^SMP-LOCKS {tagname} end$', text, re.M | re.S)
    if not m:
        return {}
    return {int(c[1]): {k: int(v) for k, v in re.findall(r'\b(klock-waits|klock-wait|klock-free|klock-timed) (\d+)\b', c[2])}
            for c in re.finditer(r'^cpu (\d+) takes (.*)$', m[1], re.M)}


def klock_words(tagname):
    """The kernel lock's wait counters of each processor on a boot, runs or idle line of the read `tagname` of
    /proc/pax-cpus, from its /proc/pax-held line read beside it: ({cpu: (wait cycles, free cycles, entries that
    waited)}, [the processors on such a line missing a word])."""
    got, miss = {}, []
    w = locks(tagname)
    for i, c in sorted(proc(tagname)['cpus'].items()):
        if c['state'] not in ('boot', 'runs', 'idle'):
            continue
        if all(k in w.get(i, {}) for k in KLOCK_WORDS):
            got[i] = tuple(w[i][k] for k in KLOCK_WORDS)
        else:
            miss.append(i)
    return got, miss


# --- the kernel lock's held counter, /proc/pax-held (kernel/klock, shipped) -------------------------------------
# `klock-held every E hz H cpus N`, the totals over the processors `klock-held takes file F memory M futex X process P
# other O fault T tick K interrupt I retake R`, `klock-held cycles ...` (the timed takes' cycles, the same classes),
# `klock-held timed T inner disk D shoot S mmspin W kthread Q`, then a line a processor `cpu I takes T timed M cycles C
# inner D S W Q`. Every counter since the boot, so a window is the difference of two reads.
HELD_CLASSES = ('file', 'memory', 'futex', 'process', 'other', 'fault', 'tick', 'interrupt', 'retake')
HELD_INNER = ('disk', 'shoot', 'mmspin', 'kthread')
# `klock-held futex ...`: the futex system call's outcomes (kernel/futex), summed over the processors; absent before
# that counter (None).
FUTEX_OUTCOMES = ('wake0', 'wake', 'woken', 'eagain', 'passed', 'parked', 'timedout', 'error', 'scanned')
# `klock-held ret-ways fast F full W`: the returns to ring 3 the walk was skipped for and those it ran for (kernel/sched's
# `ret_fast`), summed over the processors; absent before the fast way (None). RET-FAST wants F to grow by RET_PCT
# percent of the probe's calls at least.
RET_PCT = 95
MASK_SAMPLES = 20  # RET-MASK: the signals raised while blocked, the thread's and the process's in turn
# SIG-PROMPT (the sigprompt kind): each case and the signal it sends, the raises of each, the calls past the count read
# as the raise returned that the loop's handler may run at, and the microseconds the spinner's may take (timed)
SP_CASES = (('call thread', 10), ('call process', 12), ('spin thread', 10), ('spin process', 12))
SP_SAMPLES = 20
SP_CALLS = 2
SP_US = 1000


def held_parse(body):
    """A read of /proc/pax-held: a dict, or a string saying what is missing."""
    m = re.search(r'^klock-held every (\d+) hz (\d+) cpus (\d+)$', body, re.M)
    if not m:
        return 'no `klock-held every` line'
    out = dict(every=int(m[1]), hz=int(m[2]), ncpus=int(m[3]))
    for what in ('takes', 'cycles'):
        mm = re.search(rf'^klock-held {what} ' + ' '.join(rf'{c} (\d+)' for c in HELD_CLASSES) + '$', body, re.M)
        if not mm:
            return f'no `klock-held {what}` line'
        out[what] = dict(zip(HELD_CLASSES, map(int, mm.groups())))
    mm = re.search(r'^klock-held timed (\d+) inner ' + ' '.join(rf'{k} (\d+)' for k in HELD_INNER) + '$', body, re.M)
    if not mm:
        return 'no `klock-held timed` line'
    out['timed'] = int(mm[1])
    out['inner'] = dict(zip(HELD_INNER, map(int, mm.groups()[1:])))
    mm = re.search(r'^klock-held futex ' + ' '.join(rf'{k} (\d+)' for k in FUTEX_OUTCOMES) + '$', body, re.M)
    out['futex'] = dict(zip(FUTEX_OUTCOMES, map(int, mm.groups()))) if mm else None
    mm = re.search(r'^klock-held ret-ways fast (\d+) full (\d+)$', body, re.M)
    out['ways'] = dict(fast=int(mm[1]), full=int(mm[2])) if mm else None
    mm = re.search(r'^klock-held walks path (\d+) copy (\d+)$', body, re.M)
    out['walks'] = dict(path=int(mm[1]), copy=int(mm[2])) if mm else None
    mm = re.search(r'^klock-held segments n (\d+) claim-dispatch (\d+) end-release (\d+)$', body, re.M)
    out['segments'] = dict(n=int(mm[1]), claim=int(mm[2]), release=int(mm[3])) if mm else None
    mm = re.search(r'^klock-held reads n (\d+) bytes (\d+) writable (\d+) lookup (\d+) copy (\d+)$', body, re.M)
    out['reads'] = dict(zip(('n', 'bytes', 'writable', 'lookup', 'copy'), map(int, mm.groups()))) if mm else None
    mm = re.search(r'^klock-held read-hist((?: \d+:\d+)*)$', body, re.M)
    out['read_hist'] = {int(b): int(k) for b, k in re.findall(r'(\d+):(\d+)', mm[1])} if mm else None
    mm = re.search(r'^klock-held return n (\d+) signal (\d+) handback (\d+) release (\d+)$', body, re.M)
    out['ret'] = dict(zip(('n', 'signal', 'handback', 'release'), map(int, mm.groups()))) if mm else None
    out['cpus'] = {int(c[1]): dict(takes=int(c[2]), timed=int(c[3]), cycles=int(c[4]),
                                   inner=dict(zip(HELD_INNER, map(int, c.groups()[4:8]))))
                   for c in re.finditer(r'^cpu (\d+) takes (\d+) timed (\d+) cycles (\d+) inner (\d+) (\d+) (\d+) (\d+)'
                                        r'(?: klock-wait \d+ klock-free \d+ klock-waits \d+ klock-timed \d+)?$', body, re.M)}
    if len(out['cpus']) != out['ncpus']:
        return f"{len(out['cpus'])} processor lines for `cpus {out['ncpus']}`"
    return out


# /proc/pax-calls (kernel/procfs): `klock-calls every E hz H cpus N timed T takes file F memory M futex X process P
# other O` (the held counter's sample, the processors counted, their timed takes and their fresh takes by class), a
# line a call number whose takes were counted (`call NR T P U C`, short for the page: fresh takes, and of the timed
# ones the path-walk, user-copy and held cycles), each class's timed holds' log2 histogram (`hist CLASS longest L B:C
# ...`, bucket B holding [2^B, 2^(B + 1)) cycles, 8 also those below, 39 those above), and `calls-more K` or
# `hist-more K` for lines the page could not hold. Every counter since the boot.
CALL_CLASSES = ('file', 'memory', 'futex', 'process', 'other')


def calls_parse(body):
    """A read of /proc/pax-calls: a dict, or a string saying what is wrong with it."""
    m = re.search(r'^klock-calls every (\d+) hz (\d+) cpus (\d+) timed (\d+) takes ' +
                  ' '.join(rf'{c} (\d+)' for c in CALL_CLASSES) + '$', body, re.M)
    if not m:
        return 'no `klock-calls` line'
    out = dict(every=int(m[1]), hz=int(m[2]), ncpus=int(m[3]), timed=int(m[4]),
               takes=dict(zip(CALL_CLASSES, map(int, m.groups()[4:]))))
    out['calls'] = {int(c[1]): dict(takes=int(c[2]), path=int(c[3]), copy=int(c[4]), cycles=int(c[5]))
                    for c in re.finditer(r'^call (\d+) (\d+) (\d+) (\d+) (\d+)$', body, re.M)}
    out['hist'] = {h[1]: dict(longest=int(h[2]), buckets={int(b): int(n) for b, n in re.findall(r'(\d+):(\d+)', h[3])})
                   for h in re.finditer(r'^hist (\w+) longest (\d+)((?: \d+:\d+)*)$', body, re.M)}
    more = re.findall(r'^((?:calls|hist)-more \d+)$', body, re.M)
    if more:
        return f'the page ran out ({", ".join(more)})'
    bad = [x for x in body.splitlines() if x and not re.match(r'(klock-calls|call|hist) ', x)]
    if bad:
        return f'a line not read: {bad[0]!r}'
    if not out['calls']:
        return 'no call lines'
    return out


def calls_reads():
    """Every read of /proc/pax-calls the probe printed, in order: [(tag, a calls_parse result or `missing ...`)]."""
    got = []
    for mm in re.finditer(r'^SMP-CALLS (\S+) (?:begin\n(.*?)^SMP-CALLS \1 end|(missing errno \d+))$', text, re.M | re.S):
        got.append((mm[1], calls_parse(mm[2]) if mm[3] is None else f'the file is missing ({mm[3]})'))
    return got


def held_reads():
    """Every read of /proc/pax-held the probe printed, in order: [(tag, a held_parse result or `missing ...`)]."""
    got = []
    for mm in re.finditer(r'^SMP-HELD (\S+) (?:begin\n(.*?)^SMP-HELD \1 end|(missing errno \d+))$', text, re.M | re.S):
        got.append((mm[1], held_parse(mm[2]) if mm[3] is None else f'the file is missing ({mm[3]})'))
    return got


# The ledger's keys by the held counter's class: a system call by its number (kernel/klock's `class_of`, the same
# numbers), a trap from ring 3 or 0 fault, vector 32 and the known hold tick, any other vector interrupt, `other` other.
HELD_FILE = {0, 1, 2, 3, 4, 5, 6, 8, 17, 18, 19, 20, 21, 40, 74, 75, 76, 77, 78, 82, 83, 84, 85, 86, 87, 88, 89, 217, 257,
             258, 262, 263, 264, 265, 266, 267, 269, 295, 296, 316, 326, 332, 439}
HELD_MEMORY = {9, 10, 11, 12, 25, 26, 28}
HELD_PROCESS = {56, 57, 58, 59, 60, 61, 62, 200, 231, 234, 247, 322, 435}


def held_class(key):
    """The held counter's class of ledger key `key` (None: `boot`, kmain's first hold, no entry's)."""
    if key.startswith('sys:'):
        n = int(key[4:])
        return ('file' if n in HELD_FILE else 'memory' if n in HELD_MEMORY else 'futex' if n == 202 else
                'process' if n in HELD_PROCESS else 'other')
    if key.startswith('trap:') or key == 'ktrap':
        return 'fault'
    if key in ('vec:32', 'test'):
        return 'tick'
    if key.startswith('vec:'):
        return 'interrupt'
    return None if key == 'boot' else 'other'


def held_sub(e, b):
    """The window between two parsed reads (a processor first seen at `e` counts from 0)."""
    z = dict(takes=0, timed=0, cycles=0, inner=dict.fromkeys(HELD_INNER, 0))
    cpus = {i: dict(takes=c['takes'] - b['cpus'].get(i, z)['takes'], timed=c['timed'] - b['cpus'].get(i, z)['timed'],
                    cycles=c['cycles'] - b['cpus'].get(i, z)['cycles'],
                    inner={k: c['inner'][k] - b['cpus'].get(i, z)['inner'][k] for k in HELD_INNER})
            for i, c in e['cpus'].items()}
    return dict(cpus=cpus, takes={k: e['takes'][k] - b['takes'][k] for k in HELD_CLASSES},
                cycles={k: e['cycles'][k] - b['cycles'][k] for k in HELD_CLASSES}, hz=e['hz'], every=e['every'])


def ledger_pairs():
    """The ledger kind's `SMP-LEDGER pair R cycles P` lines: {R: P}, the TSC over read R's two files, read together."""
    return {int(mm[1]): int(mm[2]) for mm in re.finditer(r'^SMP-LEDGER pair (\d+) cycles (\d+)$', text, re.M)}


def ledger_reader(read):
    """The processors whose own hold a parsed ledger read found open (the reader's: one, by KLOCK-LEDGER's (a))."""
    return [i for i, c in sorted(read['cpus'].items()) if c['fresh'] - c['closed'] == 1]


def held_ledger(ledger, held, hz, pairs):
    """KLOCK-HELD-LEDGER: the held counter (every take timed) against the ledger over the ledger kind's window (the
    held reads `ledger-0` and `ledger-1`, each made right after the ledger's own and before either is printed; `ledger`
    the two ledger reads parsed; `pairs` the TSC over each pair of reads, `ledger_pairs`).

    The two windows differ by the holds closed between a ledger read and its held read: the ledger's window has those
    of pair 0 and the counter's those of pair 1. One holder at a time, so they fit in the pair's cycles. When the probe
    printed the ledger's text between the two reads, that text's console write (150 to 220 ms holding the lock on a
    nested host) sat in the gap: the ledger's window held read 0's write and the counter's read 1's. Both on one
    processor they cancel; but the probe sleeps in wait4 between the reads, and when it woke on another processor the
    first carried a write in its ledger alone and the second one in its counter alone (cpu 0 red by (b) at 2 and at 4
    processors on a nested host, the reader on cpu 1 and on cpu 2 at read 1)."""
    row = 'KLOCK-HELD-LEDGER'
    h0, h1 = held.get('ledger-0'), held.get('ledger-1')
    if h0 is None and h1 is None and not held:
        return  # a probe from before the counter reads no held file at all: not judged
    if not ledger.get(0) or not ledger.get(1):
        return fail(row, 'no two ledger reads to hold the counter to (KLOCK-LEDGER says why)')
    if not isinstance(h0, dict) or not isinstance(h1, dict):
        return fail(row, f"the held reads beside the ledger's: ledger-0 {h0 if isinstance(h0, str) else 'read'}, "
                         f"ledger-1 {h1 if isinstance(h1, str) else 'read'}" if h0 or h1 else
                    'no read of /proc/pax-held beside the ledger reads')
    if h1['every'] != 1:
        return fail(row, f"`every {h1['every']}`: the ledger kind's `pax.heldevery=1` did not reach kernel/klock")
    if 0 not in pairs or 1 not in pairs:
        return fail(row, f"no `SMP-LEDGER pair {0 if 0 not in pairs else 1} cycles` line: the held read's place beside "
                         f"the ledger's is not said, so (b) has no bound for the holds closed between them")
    d = klock_delta(ledger[0], ledger[1])
    w = held_sub(h1, h0)
    rate = h1['hz'] or hz
    slack = 2 * rate // 1000  # 2 ms of cycles
    why, said, untimed = [], [], []
    for i in sorted(set(d['cpus']) | set(w['cpus'])):
        lc, hc = d['cpus'].get(i), w['cpus'].get(i)
        if lc is None or hc is None:
            why.append(f"cpu {i} in {'the ledger' if lc else 'the counter'} alone")
            continue
        if abs(hc['takes'] - lc['fresh']) > 8:
            why.append(f"(a) cpu {i}: {hc['takes']} takes counted, the ledger {lc['fresh']}")
        # (b) below the ledger's holds never, less those closed inside pair 0 (in the ledger's window and not the
        # counter's); above them by the way from the ledger's close to the release store, at most 20,000 cycles a
        # take, and the holds closed inside pair 1 (in the counter's window alone): a timed bound (pax#1001's hosted
        # TCG boots took 22,600 to 30,400 a take at 4 processors, KVM 1,200), gated where the run is timed and printed
        # elsewhere
        over = hc['cycles'] > lc['hold'] + 20000 * hc['takes'] + pairs[1] + slack
        if hc['cycles'] < lc['hold'] - pairs[0] - slack or (over and TIMED):
            why.append(f"(b) cpu {i}: {hc['cycles']} cycles held, the ledger {lc['hold']} ({hc['takes']} takes)")
        elif over:
            untimed.append(f"cpu {i} {(hc['cycles'] - lc['hold']) // max(hc['takes'], 1)}")
        for k in HELD_INNER:
            if hc['inner'][k] > hc['cycles'] + slack:
                why.append(f"(d) cpu {i}: {k} {hc['inner'][k]} cycles waited holding, over its {hc['cycles']} held")
    lt = dict.fromkeys(HELD_CLASSES, 0)
    for name, k in d['keys'].items():
        c = held_class(name)
        if c is not None:
            lt[c] += k['spin'][1]
    tol = 8 + 2 * len(w['cpus'])
    excess = 0
    for c in HELD_CLASSES[:-1]:
        x = lt[c] - w['takes'][c]
        excess += x
        if x < -tol:
            why.append(f"(c) {c}: the counter {w['takes'][c]} takes, the ledger's keys {lt[c]}")
    if d['more']:
        why.append(f"(c) the ledger's page left {d['more']} keys out")
    if abs(excess - w['takes']['retake']) > tol:
        why.append(f"(c) the ledger's takes over the counter's {excess}, its retakes {w['takes']['retake']}")
    tk = sum(c['takes'] for c in w['cpus'].values())
    hcyc = sum(c['cycles'] for c in w['cpus'].values())
    lcyc = sum(c['hold'] for c in d['cpus'].values())
    # (b) exclusion, on every accelerator: one processor holds the lock at a time, so the counter's holds fit the
    # window (the held reads follow the ledger's, so read 1's pair, 1% of the window and 2 ms beside)
    use = hcyc / d['wall'] if d['wall'] else 0
    if hcyc > d['wall'] + d['wall'] // 100 + pairs[1] + slack:
        why.append(f"(b) exclusion: the counter's holds {use:.2f} of the {d['wall'] / rate * 1000:.0f} ms window")
    said.append(f"{tk} takes over {len(w['cpus'])} processors, held {hcyc} cycles against the ledger's {lcyc} "
                f"({(hcyc / lcyc - 1) * 100 if lcyc else 0:+.1f}%); classes " +
                ', '.join(f'{c} {w["takes"][c]}' for c in HELD_CLASSES if w['takes'][c]) +
                f"; the ledger's excess {excess} against {w['takes']['retake']} retakes; the counter's holds "
                f"{use:.2f} of the window" +
                (f"; over 20000 cycles a take beyond the ledger's at {', '.join(untimed)} ({UNTIMED})"
                 if untimed else '') +
                f"; each held read beside its ledger read within {pairs[0]} and {pairs[1]} cycles, the reader on "
                f"{'/'.join(f'cpu {i}' for i in ledger_reader(ledger[0])) or 'none'} then "
                f"{'/'.join(f'cpu {i}' for i in ledger_reader(ledger[1])) or 'none'}")
    if why:
        fail(row, '; '.join(why[:4]), why[4:])
    else:
        ok(row, said[0])


def kv(s, key):
    """The value after `key ` in a probe line: an int, or the word as written (`-`, `yes`, `0x…`)."""
    m = re.search(rf'(?:^| ){re.escape(key)} (\S+)', s)
    if not m:
        return None
    v = m[1]
    return int(v) if re.fullmatch(r'-?\d+', v) else v


def cpu(v):
    return v if isinstance(v, int) and v >= 0 else None


# --- px166 (stage 3): the kernel lock's ledger, /proc/pax-klock as the test kernel writes it ------------------------
# `klock-ledger tsc T`, then per processor `cpu I spin S fresh F contended C hold H closed K longest L key K`, then per
# key `key NAME hold C N spin C N longest L` and, where either is not 0, ` switched C kthread C` (its holds' cycles and
# count, its entries' spin cycles and takes, its longest hold since the boot, the cycles of the holds in which the
# processor's thread changed or a kernel thread ran; every counter monotonic, so a window is the difference of two
# reads; `more N` for keys the page could not hold). The shipped kernel has no such file (SMP-TESTWORDS).
def klock_parse(body):
    m = re.search(r'^klock-ledger tsc (\d+)$', body, re.M)
    if not m:
        return None
    # stage 3a, unit 2: ` longwait W` (the processor's longest single wait for the lock, since the boot) where the
    # kernel writes it, then (§13 (b)) ` in KEY` (the entry it waited in) and ` holder H[ KEY]` (the lock's holder as
    # the wait began, with its open hold's key)
    cpus = {int(mm[1]): dict(spin=int(mm[2]), fresh=int(mm[3]), cont=int(mm[4]), hold=int(mm[5]), closed=int(mm[6]),
                             longest=int(mm[7]), lkey=mm[8], longwait=int(mm[9]) if mm[9] else None, lwin=mm[10],
                             lwholder=int(mm[11]) if mm[11] else None, lwhkey=mm[12])
            for mm in re.finditer(r'^cpu (\d+) spin (\d+) fresh (\d+) contended (\d+) hold (\d+) closed (\d+) '
                                  r'longest (\d+) key (\S+)(?: longwait (\d+))?(?: in (\S+))?(?: holder (\d+)(?: (\S+))?)?$',
                                  body, re.M)}
    keys = {}
    # a key line: its holds (cycles, count), its entries' spin (cycles, takes), its longest hold since the boot, then
    # its switched and kernel-thread cycles when either is not 0; or, as the first test kernels wrote it, switched and
    # kthread (always) before the spin and no longest
    # stage 3a, unit 2: ` shortest S` after the longest on the `test` key (the known hold's shortest)
    for mm in re.finditer(r'^key (\S+) hold (\d+) (\d+)(?: switched (\d+) kthread (\d+))? spin (\d+) (\d+)'
                          r'(?: longest (\d+))?(?: shortest (\d+))?(?: switched (\d+) kthread (\d+))?$', body, re.M):
        g = [int(x) if x else 0 for x in mm.groups()[1:]]
        keys[mm[1]] = dict(hold=(g[0], g[1]), switched=g[2] + g[8], kthread=g[3] + g[9], spin=(g[4], g[5]),
                           longest=g[6] if mm[8] else None, shortest=g[7] if mm[9] else None)
    more = re.search(r'^more (\d+)$', body, re.M)
    # stage 3a, unit 2 (pax#572): `longest since-read`: the keys' longest holds and the longest waits are counted since
    # the previous read of the file, so a read's are its window's own (else since the boot)
    window = re.search(r'^longest since-read$', body, re.M) is not None
    # stage 3a, unit 2: the kernel's own TSC rate, measured at the boot against the HPET (the known hold is timed at it)
    khz = re.search(r'^klock-ledger hz (\d+)$', body, re.M)
    return dict(tsc=int(m[1]), cpus=cpus, keys=keys, more=int(more[1]) if more else 0, window=window,
                khz=int(khz[1]) if khz else 0)


# Stage 3a, unit 2, amendment 2: the memory calls' keys. Off the kernel lock, an unmap or protect asks shootdowns
# without it, and a target inside another key's hold (interrupts off) answers only when that hold ends; SHOOT-EXPOSURE
# prints the longest such hold per window against the wait's 1 s bound.
MEM_KEYS = {'sys:9', 'sys:10', 'sys:11', 'sys:12', 'sys:25', 'sys:26', 'sys:28'}
SHOOT_BOUND = 4000000000  # kernel/tlb's TSC_BOUND: a shootdown's wait, in TSC cycles (1 s at 4 GHz)
# lockled's words taken off the kernel lock since stage 3a's second unit (KLOCK-LEDGER (d) allows one held per processor)
OFF_LOCK_WORDS = ('shoot', 'frames', 'mm')


def shoot_exposure(p1, hz, lead=True):
    # the longest hold at the window's second read of a key other than the memory calls', kmain's first (`boot`) and the
    # known hold (`test`); in the window where the kernel counts since the previous read, else since the boot
    hz = p1.get('khz') or hz
    best = None
    for name, k in p1['keys'].items():
        if name in MEM_KEYS or name in ('boot', 'test') or k.get('longest') is None:
            continue
        if best is None or k['longest'] > best[0]:
            best = (k['longest'], name)
    pre = 'the longest hold of a call other than the memory calls ' if lead else ''
    if best is None or not hz:
        return pre + 'not read (no key with a longest hold, or no rate)'
    ms = best[0] / hz * 1000
    return (f'{pre}{ms:.2f} ms ({best[1]}), {"in the window" if p1.get("window") else "since the boot"}, '
            f'{ms / 1000:.4f} of the 1 s bound')


def klock_delta(b, e):
    # the window between two reads: the processors' and keys' counters subtracted (a key first seen at `e` counts
    # from 0); a key's longest hold is e's, since the boot (a maximum, never reset)
    z = dict(hold=(0, 0), switched=0, kthread=0, spin=(0, 0))
    cpus = {i: {k: c[k] - b['cpus'].get(i, {}).get(k, 0) for k in ('spin', 'fresh', 'cont', 'hold', 'closed')}
            for i, c in e['cpus'].items()}
    for i, c in e['cpus'].items():  # stage 3a, unit 2: the longest single wait, e's (a maximum since the boot), and
        for k in ('longwait', 'lwin', 'lwholder', 'lwhkey'):  # the calls behind it (§13 (b)) where the kernel says them
            cpus[i][k] = c.get(k)
    keys = {}
    for name, k in e['keys'].items():
        o = b['keys'].get(name, z)
        keys[name] = dict(hold=(k['hold'][0] - o['hold'][0], k['hold'][1] - o['hold'][1]),
                          switched=k['switched'] - o['switched'], kthread=k['kthread'] - o['kthread'],
                          spin=(k['spin'][0] - o['spin'][0], k['spin'][1] - o['spin'][1]), longest=k.get('longest'))
    return dict(wall=e['tsc'] - b['tsc'], cpus=cpus, keys=keys, more=max(b['more'], e['more']), window=e.get('window'))


# px166 (stage 3a, unit 1): the lock ledger's lines in /proc/pax-klock, as the test build's lockled writes them:
# `lock-ranks checked|off`, then `lock WORD cpu C took N gave G contended K spin S hold H longest L` per word and
# processor that took it (every counter monotonic). None when the read has no `lock-ranks` line.
# Stage 3a, unit 2: each per-processor line gains ` slow S longwait W` (takes over 10,000 cycles whose first look found
# the word free and whose first exchange held: the host's, not a wait; the longest single wait since the boot), its
# contended count is then the takes whose first look found the word held or whose first exchange failed, and
# `lockall WORD took N gave G contended K slow S spin P hold H longest L longwait W cpu I` lines, each word summed over
# the processors (the longest and the longest wait the largest, with the processor of the wait), come first, so the
# page holds them at any processor count.
def lock_parse(body):
    m = re.search(r'^lock-ranks (checked|off)$', body, re.M)
    if not m:
        return None
    words = {(mm[1], int(mm[2])): dict(took=int(mm[3]), gave=int(mm[4]), cont=int(mm[5]), spin=int(mm[6]),
                                       hold=int(mm[7]), longest=int(mm[8]), slow=int(mm[9] or 0),
                                       longwait=int(mm[10]) if mm[10] else None)
             for mm in re.finditer(r'^lock (\S+) cpu (\d+) took (\d+) gave (\d+) contended (\d+) spin (\d+) hold (\d+) '
                                   r'longest (\d+)(?: slow (\d+) longwait (\d+))?$', body, re.M)}
    # stage 3a, unit 2 (§13 (b), the holder's call word): the mm line's longest wait with ` in KEY` (the call it was
    # made in) and ` holder H[ KEY]` (the holder's processor and call, read from kernel/tlb's spin); `mmcall KEY hold C
    # N`, the mm class's holds summed over the processors by the call that held it (the four memory calls)
    alls = {mm[1]: dict(took=int(mm[2]), gave=int(mm[3]), cont=int(mm[4]), slow=int(mm[5]), spin=int(mm[6]),
                        hold=int(mm[7]), longest=int(mm[8]), longwait=int(mm[9]), lwcpu=int(mm[10]), lwin=mm[11],
                        lwholder=int(mm[12]) if mm[12] else None, lwhkey=mm[13])
            for mm in re.finditer(r'^lockall (\S+) took (\d+) gave (\d+) contended (\d+) slow (\d+) spin (\d+) '
                                  r'hold (\d+) longest (\d+) longwait (\d+) cpu (\d+)(?: in (\S+))?'
                                  r'(?: holder (\d+)(?: (\S+))?)?$', body, re.M)}
    mmcall = {mm[1]: (int(mm[2]), int(mm[3])) for mm in re.finditer(r'^mmcall (\S+) hold (\d+) (\d+)$', body, re.M)}
    # amendment 11: the mm class's spin under the kernel lock by the call it was made in (`mmspin mem C fault C exec C
    # other C`: the memory calls' entries, user faults, execve, the rest) and the memory calls' entries' waits off the
    # lock (`mmoff waits N cycles C longest L rounds R fallbacks F`), each summed over the processors
    sp = re.search(r'^mmspin mem (\d+) fault (\d+) exec (\d+) other (\d+)$', body, re.M)
    mmspin = dict(mem=int(sp[1]), fault=int(sp[2]), exec=int(sp[3]), other=int(sp[4])) if sp else None
    observer = re.search(r'^mmobserver nonmem (\d+) active (\d+)$', body, re.M)
    mmobserver = dict(cycles=int(observer[1]), active=int(observer[2])) if observer else None
    # amendment 12: ` refused R moved M`, the entries refused after a wait (ended in place while they waited) and those
    # that took a word other than the one they waited for (their area moved, or their space passed to them)
    # amendment 13: ` served A B C D lost L deferred D healed H`, the entries served at rounds 1-4, the tries after a wait
    # not served, the deferrals to a reservation and the stale reservations healed
    of = re.search(r'^mmoff waits (\d+) cycles (\d+) longest (\d+) rounds (\d+) fallbacks (\d+)'
                   r'(?: refused (\d+) moved (\d+))?(?: served (\d+) (\d+) (\d+) (\d+) lost (\d+) deferred (\d+) '
                   r'healed (\d+))?$', body, re.M)
    mmoff = dict(waits=int(of[1]), cycles=int(of[2]), longest=int(of[3]), rounds=int(of[4]), fallbacks=int(of[5]),
                 refused=int(of[6]) if of[6] else None, moved=int(of[7]) if of[7] else None,
                 served=tuple(int(of[i]) for i in range(8, 12)) if of[8] else None,
                 lost=int(of[12]) if of[12] else None, deferred=int(of[13]) if of[13] else None,
                 healed=int(of[14]) if of[14] else None) if of else None
    # stage 3a.3: the shared retry's witness (`mmrestart waits W refused R stale S`, since the boot): its waits off the
    # lock, the callers refused after a wait and the tries made after a wait with an identity that no longer held
    rs = re.search(r'^mmrestart waits (\d+) refused (\d+) stale (\d+)$', body, re.M)
    mmrestart = dict(waits=int(rs[1]), refused=int(rs[2]), stale=int(rs[3])) if rs else None
    return dict(checked=m[1] == 'checked', words=words, all=alls, mmcall=mmcall, mmspin=mmspin, mmoff=mmoff,
                mmrestart=mmrestart,
                mmobserver=mmobserver, mmobserver_count=len(re.findall(r'^mmobserver\b', body, re.M)),
                mmspin_count=len(re.findall(r'^mmspin\b', body, re.M)),
                window=re.search(r'^longest since-read$', body, re.M) is not None,
                # stage 3a, unit 2: the per-processor lines left out so the page holds every key
                cpus_out=re.search(r'^lock-cpus left out$', body, re.M) is not None)


def lock_sums(lp):
    # each word's counters over the processors: the lockall lines where the kernel writes them, else the per-processor
    # lines summed (a kernel before them)
    if lp.get('all'):
        return lp['all']
    out = {}
    for (word, _i), c in lp['words'].items():
        t = out.setdefault(word, dict(took=0, gave=0, cont=0, slow=0, spin=0, hold=0, longest=0, longwait=None, lwcpu=None))
        for k in ('took', 'gave', 'cont', 'slow', 'spin', 'hold'):
            t[k] += c[k]
        t['longest'] = max(t['longest'], c['longest'])
    return out


def lock_wait(b, e, wall, hz=0):
    # each word over the window: its spin summed over the processors against the wall, contended (and, where the
    # kernel writes them, slow), taken, and its longest single wait since the boot with the processor
    return lock_wait_sum([(b, e)], wall, hz)


def lock_wait_sum(pairs, wall, hz=0):
    # lock_wait over several windows, each a (before, after) pair of reads (stage 3a, unit 2: the build's batches),
    # summed against their walls; the longest single wait the largest of the windows', with the calls behind it where
    # the kernel writes them
    agg = {}
    for b, e in pairs:
        sb, se = lock_sums(b), lock_sums(e)
        for word, c in se.items():
            o = sb.get(word, {})
            t = agg.setdefault(word, dict(spin=0, cont=0, took=0, slow=0, lw=None))
            for k in ('spin', 'cont', 'took', 'slow'):
                t[k] += (c.get(k) or 0) - (o.get(k) or 0)
            if c.get('longwait') is not None and (t['lw'] is None or c['longwait'] > t['lw']['longwait']):
                t['lw'] = c
    alls = all(e.get('all') for _b, e in pairs)
    window = all(e.get('window') for _b, e in pairs)
    out = []
    for word in sorted(agg):
        t = agg[word]
        txt = f'{word} spin {100 * t["spin"] / wall if wall else 0:.2f}% of the window, {t["cont"]} contended, '
        if alls:
            txt += f'{t["slow"]} slow, '
        txt += f'{t["took"]} taken'
        c = t['lw']
        if c is not None and hz:
            txt += (f', longest single wait {"in the window" if window else ""}'.rstrip() +
                    f' {c["longwait"] / hz * 1e6:.1f} us (cpu {c["lwcpu"]}{who(c)})')
        out.append(txt)
    return out or ['no word taken']


def who(c):
    # stage 3a, unit 2 (§13 (b), the holder's call word): the call a longest wait was made in and its holder's
    # processor and call, where the kernel writes them ('' where it writes neither)
    s = f', in {c["lwin"]}' if c.get('lwin') else ''
    if c.get('lwholder') is not None:
        s += f'; the holder cpu {c["lwholder"]}' + (f' in {c["lwhkey"]}' if c.get('lwhkey') else '')
    return s


MM_CALLS = {'sys:9': 'mmap', 'sys:10': 'mprotect', 'sys:11': 'munmap', 'sys:12': 'brk'}


def midcall_offlock(pairs, wall, label, expected, forced=False):
    """Strict integer bound; missing/ambiguous/regressed counters cannot pass."""
    count = 'three' if expected == 3 else 'one'
    if len(pairs) != expected:
        fail('MM-MIDCALL-OFFLOCK', f'{label}: expected {count} complete unique windows')
        return
    if wall <= 0:
        fail('MM-MIDCALL-OFFLOCK', f'{label}: expected positive ordered window cycles')
        return
    if any(not b or not e or any(x.get('mmspin') is None or x.get('mmspin_count') != 1 for x in (b, e))
           for b, e in pairs):
        fail('MM-MIDCALL-OFFLOCK', f'{label}: no unique mmspin counters in every before/after read')
        return
    if any(x.get('mmobserver') is None or x.get('mmobserver_count') != 1 for pair in pairs for x in pair):
        fail('MM-MIDCALL-OFFLOCK', f'{label}: missing or ambiguous observer counters')
        return
    total = 0
    gross = 0
    observer = 0
    for b, e in pairs:
        delta = {k: e['mmspin'][k] - b['mmspin'][k] for k in ('mem', 'fault', 'exec', 'other')}
        if any(v < 0 for v in delta.values()):
            fail('MM-MIDCALL-OFFLOCK', f'{label}: mmspin counters moved backwards')
            return
        raw = sum(delta[k] for k in ('fault', 'exec', 'other'))
        excluded = e['mmobserver']['cycles'] - b['mmobserver']['cycles']
        if excluded < 0 or excluded > raw or b['mmobserver']['active'] != 0 or e['mmobserver']['active'] != 0:
            fail('MM-MIDCALL-OFFLOCK', f'{label}: backwards, active or oversized observer evidence')
            return
        gross += raw
        observer += excluded
        total += raw - excluded
    print(f'INFO MM-OBSERVER-WAIT {tag}: {label}: gross-spin-cycles {gross}, observer-cycles {observer}, '
          f'eligible-spin-cycles {total}, window-cycles {wall}')
    # Truncate the display rather than round a passing value up to 1%; raw
    # cycle counts and the integer comparison remain authoritative.
    scaled = total * 100000000 // wall
    pct = f'{scaled // 1000000}.{scaled % 1000000:06d}'
    message = (f'{label}: the calls other than memory calls spun {pct}% of the window under the kernel lock '
               f'(spin-cycles {total}, window-cycles {wall}; under 1%; gross-spin-cycles {gross}, observer-cycles {observer})')
    if forced:
        ok('MM-MIDCALL-OFFLOCK', message + ' (printed, not gated: forcing words)')
    elif total * 100 >= wall:
        fail('MM-MIDCALL-OFFLOCK', message)
    else:
        ok('MM-MIDCALL-OFFLOCK', message)


def entry_offlock(pairs, wall, hz):
    # amendment 11: over the windows, the memory calls' entries' spin for an mm word under the kernel lock (its part
    # of the wall), the spin by the waiter's call, and the entries' waits off the lock; None where a read has no
    # `mmspin` line
    if not pairs or any(b.get('mmspin') is None or e.get('mmspin') is None for b, e in pairs):
        return None
    sp = {k: sum(e['mmspin'][k] - b['mmspin'][k] for b, e in pairs) for k in ('mem', 'fault', 'exec', 'other')}
    by = (f"the mm spin under the lock by the waiter's call: the memory calls {100 * sp['mem'] / wall:.2f}%, faults "
          f"{100 * sp['fault'] / wall:.2f}%, execve {100 * sp['exec'] / wall:.2f}%, other {100 * sp['other'] / wall:.2f}%")
    off = 'no `mmoff` line'
    if all(b.get('mmoff') is not None and e.get('mmoff') is not None for b, e in pairs):
        o = {k: sum(e['mmoff'][k] - b['mmoff'][k] for b, e in pairs) for k in ('waits', 'cycles', 'fallbacks')}
        lg = max(e['mmoff']['longest'] for _b, e in pairs)
        rd = max(e['mmoff']['rounds'] for _b, e in pairs)
        off = (f"off the lock: {o['waits']} waits, the longest {lg / hz * 1000 if hz else 0:.2f} ms, at most {rd} rounds, "
               f"{o['fallbacks']} fallbacks")
    return dict(share=sp['mem'] / wall if wall else 0.0, by=by, off=off)


def entry_rounds(pairs):
    # amendment 13: over the windows, the entries served at rounds 1-4, the fallbacks, the tries after a wait not served,
    # the deferrals and the stale reservations healed; None where a read has no round counts
    if not pairs or any((b.get('mmoff') or {}).get('served') is None or (e.get('mmoff') or {}).get('served') is None
                        for b, e in pairs):
        return None
    sv = [sum(e['mmoff']['served'][i] - b['mmoff']['served'][i] for b, e in pairs) for i in range(4)]
    o = {k: sum(e['mmoff'][k] - b['mmoff'][k] for b, e in pairs) for k in ('fallbacks', 'lost', 'deferred', 'healed')}
    return dict(served=sv, **o)


def mm_calls(pairs, hz):
    # stage 3a, unit 2: the mm class's holds by the call that held them over the windows, and the mean mmap hold
    # against the split's prediction (within 20% of the trunk's 3.7-5.3 ms, 2.96-6.36; falsified if it doubles, past
    # twice 3.7-5.3, 7.4-10.6), printed
    mc = {}
    for b, e in pairs:
        for k, (cy, n) in e.get('mmcall', {}).items():
            o = b.get('mmcall', {}).get(k, (0, 0))
            t = mc.get(k, (0, 0))
            mc[k] = (t[0] + cy - o[0], t[1] + n - o[1])
    if not mc:
        return '; no mm hold by call (no mmcall line): the mean mmap hold not read'
    if not hz:
        return '; the mm holds by call: no TSC rate to time them'
    parts = [f'{MM_CALLS.get(k, k)} ({k}) {n} at {cy / n / hz * 1000:.2f} ms'
             for k, (cy, n) in sorted(mc.items(), key=lambda kv: int(kv[0].split(':')[1])) if n]
    txt = '; the mm holds by call: ' + (', '.join(parts) if parts else 'none in the windows')
    cy, n = mc.get('sys:9', (0, 0))
    if not n:
        return txt + '; no mmap among them: the mean mmap hold not read'
    m = cy / n / hz * 1000
    dbl = 'no' if m < 7.4 else 'yes' if m > 10.6 else 'in the band'
    return txt + (f'; the mean mmap hold {m:.2f} ms (the prediction: within 20% of 3.7-5.3 ms, 2.96-6.36: '
                  f'{"held" if 2.96 <= m <= 6.36 else "NOT held"}; falsified at twice 3.7-5.3, 7.4-10.6: {dbl})')


def klock_longwait(d, hz):
    # the kernel lock's longest single wait since the boot over the processors, with the processor ('' where the
    # kernel writes none)
    lw = [(c['longwait'], i) for i, c in d['cpus'].items() if c.get('longwait') is not None]
    if not lw or not hz:
        return ''
    w, i = max(lw)
    c = d['cpus'][i]
    return (f'; longest single wait {"in the window" if d.get("window") else "since the boot"} {w / hz * 1e6:.1f} us '
            f'(cpu {i}{who(c)})')


def mm_off_klock(d, keys, name, over, where, miss=False):
    # MM-OFF-KLOCK's verdict on the window `d`. Stage 3a, unit 2: where the page left keys out (`more N`), an asked key
    # absent cannot be read as 0.00 (red, unreadable), and an asked key present gives an upper bound (the left-out keys'
    # holds would only lower its share). `miss`: the ledger kind's reading, the prediction the split's note made and
    # its first readings falsified (0.09-0.10), printed under the row's name (`MISS` at or over the bound), never red
    more = d.get('more', 0)
    absent = [k for k in keys if k not in d['keys']]
    if more and absent:
        (missed if miss else fail)('MM-OFF-KLOCK', f'the page left out {more} keys {where}, {name} among them: its share '
                                                   f'cannot be read')
        return
    sh = mm_share(d, keys)
    txt = f"{name} {sh:.2f} of the kernel lock's hold cycles{over}"
    note = f'; an upper bound: the page left out {more} keys' if more else ''
    if sh >= 0.05 and miss:
        missed('MM-OFF-KLOCK', txt + f' (0.05 at most{note}: the prediction notes/smp-mm-lock.md made for the split, '
                                     f'falsified; printed, not gated)')
    elif sh >= 0.05:
        fail('MM-OFF-KLOCK', txt + f' (0.05 at most{note})')
    else:
        ok('MM-OFF-KLOCK', txt + f' (under 0.05{note})' + (' (printed, not gated: the prediction notes/smp-mm-lock.md '
                                                            'made for the split)' if miss else ''))


def mm_munmap_hold(d, hz):
    # MM-MUNMAP-HOLD (stage 3a, unit 2, the claim on what the split changes): munmap's time under the kernel lock a
    # call in the ledger kind, against getpid's mean hold in the same window. The ledger worker makes eight getpid calls
    # to each munmap (probe.c's ledger_worker), so munmap's calls are getpid's holds over eight, and the ratio is eight
    # times munmap's hold cycles over getpid's. Three at most: off the lock a munmap holds it twice (the entry's checks
    # and give, the retake to the return), each about a getpid; under it (the trunk) a call held it 120 getpids' worth.
    # A key asked for that the page left out is red as unreadable; gated where the timed bounds are, printed elsewhere.
    row = 'MM-MUNMAP-HOLD'
    more = d.get('more', 0)
    m, g = d['keys'].get('sys:11'), d['keys'].get('sys:39')
    if m is not None and not m['hold'][0]:
        ok(row, 'munmap (sys:11) held the kernel lock 0 cycles in the window')
        return
    if more and (m is None or g is None):
        lost = ' and '.join(f'no {nm}' for nm, k in (('munmap (sys:11)', m), ('getpid (sys:39)', g)) if k is None)
        fail(row, f"the page left out {more} keys at the window's end and kept {lost}: munmap's hold a call cannot be "
                  f"read")
        return
    if m is None:
        ok(row, 'munmap (sys:11) never held the kernel lock in the window')
        return
    if g is None or not g['hold'][0] or not g['hold'][1]:
        fail(row, "no getpid (sys:39) holds in the window to count munmap's calls by (eight to each)")
        return
    calls = g['hold'][1] / 8
    per, each = m['hold'][0] / calls, g['hold'][0] / g['hold'][1]
    x = per / each

    def us(c):
        return f'{c / hz * 1e6:.1f} us' if hz else f'{c:.0f} cycles'
    txt = (f'munmap (sys:11) {us(per)} under the kernel lock a call ({m["hold"][1]} holds over {calls:.0f} calls), '
           f'{x:.2f} getpid holds ({us(each)} each)')
    if x <= 3.0:
        ok(row, txt + ' (3 at most)')
    elif TIMED:
        fail(row, txt + ' (3 at most)')
    else:
        ok(row, txt + f' (3 at most; {UNTIMED})')


def mm_klock_use(use, wall_ms):
    # MM-KLOCK-USE (stage 3a, unit 2, the claim on what the split changes): the kernel lock's held fraction of the
    # ledger kind's window, the processors' holds summed over the wall (KLOCK-LEDGER's (b)). Under 0.35 at 2 (the trunk
    # 0.98, the split's first readings 0.17-0.18); printed at 4 (0.35 at the split's third), and printed where the
    # timed bounds are not held
    row = 'MM-KLOCK-USE'
    txt = f'the kernel lock held {use:.2f} of the {wall_ms:.0f} ms window'
    if N != 2:
        ok(row, txt + f' (printed at {N}; the bound, 0.35, is at 2)')
    elif use < 0.35:
        ok(row, txt + ' (under 0.35 at 2)')
    elif TIMED:
        fail(row, txt + ' (under 0.35 at 2)')
    else:
        ok(row, txt + f' (under 0.35 at 2; {UNTIMED})')


def mm_share(d, keys):
    # the named keys' hold cycles against every key's, over a window (0 when nothing was held)
    tot = sum(k['hold'][0] for k in d['keys'].values())
    return sum(d['keys'].get(k, dict(hold=(0, 0)))['hold'][0] for k in keys) / tot if tot else 0.0


def klock_wait(d):
    # each processor's spin over the window's wall, to a tenth of a percent (amendment 11: a falsifier at 30% is read
    # against 30.0, not a rounded 30)
    return [round(100 * d['cpus'][i]['spin'] / d['wall'], 1) if d['wall'] else 0.0 for i in sorted(d['cpus'])]


def klock_holds(d, hz, top=6):
    # the lock held (all processors' holds over the window's wall); each key's share of the holds, its mean, its count
    # and its longest hold since the boot, the largest first; the switched and kernel-thread parts said where they are
    # At one processor the test kernel writes no cpu lines (it counts no processors before kernel/smp starts the
    # others): the lock's use is then not said, and each key's share is of the keys' own holds.
    tot = sum(c['hold'] for c in d['cpus'].values())
    if not d['cpus']:
        tot = sum(k['hold'][0] for k in d['keys'].values())
        out = ["no cpu lines (one processor), the lock's use not said"]
    else:
        out = [f'the lock held {tot / d["wall"]:.2f} of the window' if d['wall'] else 'no window']
    if d.get('more'):
        out.append(f'{d["more"]} keys past the page left out')
    for name, k in sorted(d['keys'].items(), key=lambda kv: -kv[1]['hold'][0])[:top]:
        c, n = k['hold']
        if not c:
            continue
        mean = f'{c / n / hz * 1e6:.1f} us' if n and hz else '-'
        if k.get('longest') is not None and hz:
            mean += f', longest {"in the window" if d.get("window") else "since the boot"} {k["longest"] / hz * 1000:.2f} ms'
        parts = ''.join(f', {kind} {k[kind] / c:.2f}' for kind in ('switched', 'kthread') if k[kind])
        out.append(f'{name} {c / tot:.2f} of the holds, {n} at {mean}{parts}' if tot else name)
    return out


def tsc_hz():
    m = re.search(r'^(?:SMP-PROBE tsc-hz|BENCH TSC-HZ) (\d+)', text, re.M)
    return int(m[1]) if m else 0


def bad_lines(ending=False):
    # ending: a boot that runs the end (the end kinds, testwords). There a program killed by SIGHUP between the probe's
    # `SMP-END asking reboot(2)` and `PAX: the end:` is the end's own: pid 1, the controlling process, ends first and
    # its terminal's hangup sends its foreground group SIGHUP, taken before their SIGTERM (a lower number first)
    lo, hi = (text.find('SMP-END asking reboot(2)'), text.find('PAX: the end:')) if ending else (-1, -1)
    return [m[0] for m in BAD.finditer(text)
            if not (0 <= lo < m.start() < hi and re.match(r'user: \S+ pid \d+ killed: SIGHUP\b', m[0]))]


def mask_hex(n):
    return format((1 << n) - 1, 'x')


def online(n):
    return '0' if n == 1 else f'0-{n - 1}'


# --- the register dumps ------------------------------------------------------------------------
def dumps():
    out = []
    for k in (2, 5, 8):
        p = pathlib.Path(f'{a.serial}.cmd{k}')
        if p.exists():
            out.append(p.read_text(errors='replace'))
    return out


def parse_dump(d):
    found = {}
    for part in re.split(r'^(?=CPU#\d+)', d, flags=re.M):
        m = re.match(r'CPU#(\d+)', part)
        if not m:
            continue
        r = {}
        for key, pat in (('rip', r'\b[RE]IP=([0-9a-f]+)'), ('hlt', r'\bHLT=([01])'), ('rfl', r'\b[RE]FL=([0-9a-f]+)')):
            mm = re.search(pat, part, re.M)
            r[key] = int(mm[1], 16) if mm else None
        found[int(m[1])] = r
    return found


def symbols():
    if a.symbols:
        out = pathlib.Path(a.symbols).read_text()
    else:
        out = ''
        for tool in ('nm', 'llvm-nm'):
            try:
                out = subprocess.run([tool, '-S', '--defined-only', a.elf], capture_output=True, text=True, check=True).stdout
                break
            except (OSError, subprocess.CalledProcessError, TypeError):
                continue
    syms = {}
    for ln in out.splitlines():
        f = ln.split()
        if len(f) == 4:
            syms[f[3]] = (int(f[0], 16), int(f[1], 16))
    return syms


# --- SMP-ACTIVE (and the one-processor and capped forms) ------------------------------------------
def active_facts(p, want_active, want_started, strict):
    """What SMP-ACTIVE checks, as a list of what is wrong; `strict` adds sched_setaffinity's answer."""
    why = []
    act = lines('SMP-ACTIVE')
    if p is None:
        return ['no /proc/pax-cpus read at the start (the probe died?)']
    if p['active'] != want_active or p['started'] != want_started:
        why.append(f'active {p["active"]} of {want_active}, started {p["started"]} of {want_started}')
    if not act:
        return why + ['no SMP-ACTIVE line']
    s = act[0]
    if str(kv(s, 'online')) != online(want_active):
        why.append(f'online {kv(s, "online")!r}, want {online(want_active)!r}')
    ret, mask = kv(s, 'affinity-ret'), kv(s, 'mask')
    if not isinstance(ret, int) or ret < 8 or mask != hex((1 << want_active) - 1):
        why.append(f'sched_getaffinity {ret} mask {mask}, want {hex((1 << want_active) - 1)}')
    if strict and kv(s, 'setaffinity-ret') != 0:
        why.append(f'sched_setaffinity {kv(s, "setaffinity-ret")}, want 0')
    if str(kv(s, 'cpus-allowed')) != mask_hex(want_active) or str(kv(s, 'cpus-allowed-list')) != online(want_active):
        why.append(f'status Cpus_allowed {kv(s, "cpus-allowed")} list {kv(s, "cpus-allowed-list")}, '
                   f'want {mask_hex(want_active)} and {online(want_active)}')
    return why


# --- SMP-RUN -------------------------------------------------------------------------------------
def run_rounds():
    rounds = {}
    for s in lines('SMP-RUN'):
        m = re.match(r'round (\d+) (.*)$', s)
        if not m:
            continue
        r = rounds.setdefault(int(m[1]), dict(samples=[]))
        rest = m[2]
        if rest.startswith('lone '):
            r['lone_wall'], r['lone_cpu'], r['lone_status'] = kv(rest, 'wall-us'), kv(rest, 'cpu-us'), kv(rest, 'status')
        elif rest.startswith('workers'):
            r['workers'] = [int(x) for x in rest.split()[1:]]
        elif rest.startswith('jobs '):
            r['jobs'], r['wall'] = kv(rest, 'jobs'), kv(rest, 'wall-us')
            c = kv(rest, 'cpu-us')
            r['cpus'] = [int(x) for x in str(c).split(',')] if c is not None else []
            r['bad'] = kv(rest, 'bad-status')
        elif rest.startswith('phase-ticks'):
            r['phase'] = kv(rest, 'phase-ticks')
            r['user'] = {int(i): (None if d == '-' else int(d)) for i, d in re.findall(r' (\d+):([+-]?\d+|-)', rest)}
        elif rest.startswith('sample'):
            r['samples'].append({int(i): v for i, v in re.findall(r' (\d+):(\S+)', rest)})
            sp = re.search(r' sampler (\d+)', rest)
            if sp:
                r.setdefault('sampler', set()).add(sp[1])
    return rounds


def run_check(n, nrounds, cap=None):
    """SMP-RUN's checks over its rounds (cap: processors cap and up must stay out of it)."""
    rounds = run_rounds()
    why, info = [], []
    if 'SMP-RUN done' not in text:
        why.append('no `SMP-RUN done` (the probe stopped inside the row)')
    if sorted(rounds) != list(range(nrounds)) or any('wall' not in r or 'lone_wall' not in r for r in rounds.values()):
        return why + [f'rounds {sorted(rounds)} incomplete, want {nrounds}'], info
    runners = cap or n
    # two checks depend on the host running every virtual processor at once (each processor's ring-3 ticks, workers
    # seen on N-1 processors): held only where the processors that run threads fit the take's host CPUs (--host-cpus;
    # unknown counts as fitting), under KVM or TCG alike; otherwise printed with the reason (the hosted job: 16 under
    # TCG on a four-thread runner)
    fits = a.host_cpus == 0 or runners <= a.host_cpus
    loose = []
    for k, r in sorted(rounds.items()):
        if r['lone_status'] != '0x0' or r['bad'] != 0:
            why.append(f'round {k}: lone status {r["lone_status"]}, bad statuses {r["bad"]}')
        short = [c for c in r['cpus'] if c < 0.8 * r['lone_cpu']]
        if short or len(r['cpus']) != n:
            share = f'round {k}: workers\' CPU {r["cpus"]} us against the lone {r["lone_cpu"]} us (0.8 at least each)'
            if TIMED or len(r['cpus']) != n:
                why.append(share)
            else:
                info.append(f'{share}; {SHARES}')
        phase = r.get('phase') or 0
        lows = [i for i in range(runners) if (r['user'].get(i) or 0) < phase / 2]
        if lows:
            (why if fits else loose).append(f'round {k}: processors {lows} gained fewer than half the phase\'s {phase} '
                                            f'ticks in ring 3: { {i: r["user"].get(i) for i in sorted(r["user"])} }')
        workers = set(r.get('workers', []))
        seen = sorted({i for s in r['samples'] for i, v in s.items() if v.isdigit() and int(v) in workers})
        # the sampler reads on a processor of its own each time, which can never show a worker then
        sat = sorted({i for s in r['samples'] for i, v in s.items() if v in r.get('sampler', set())})
        info.append(f'round {k}: wall {r["wall"]} us against the lone {r["lone_wall"]} us '
                    f'({r["wall"] / max(r["lone_wall"], 1):.2f}x); workers seen on {seen}'
                    + (f' (the sampler on {sat})' if sat else ''))
        if cap:
            outside = [i for i in seen if i >= cap]
            gained = [i for i in range(cap, n) if (r['user'].get(i) or 0) > 0]
            if outside or gained:
                why.append(f'round {k}: processors past the cap ran workers {outside} or gained ring-3 ticks {gained}')
        elif len(seen) < n - 1:
            (why if fits else loose).append(f'round {k}: workers seen running on {seen}, want {n - 1} processors at least')
    if loose:
        info.append(f'host-dependent checks printed, not gated: {runners} processors on {a.host_cpus} host CPUs: '
                    + '; '.join(loose))
    if not TIMED and not cap:
        info.append(UNTIMED)
    if TIMED and not cap:
        ratio = min(r['wall'] for r in rounds.values()) / max(min(r['lone_wall'] for r in rounds.values()), 1)
        if ratio > 1.5:
            why.append(f'{n} workers took {ratio:.2f} times one worker\'s wall (1.5 at most, minimum of {nrounds} rounds)')
    return why, info


# --- SMP-TLB -----------------------------------------------------------------------------------
def tlb_check():
    why, info = [], []
    prot = [s for s in lines('SMP-TLB') if s.startswith('protect ')]
    repl = [s for s in lines('SMP-TLB') if s.startswith('replace ')]
    if 'SMP-TLB done' not in text or len(prot) != 5 or len(repl) != 5:
        why.append(f'{len(prot)} protect and {len(repl)} replace rounds, want 5 each, and `SMP-TLB done`')
    fast = 0
    for s in prot + repl:
        b, c = cpu(kv(s, 'b-cpu')), cpu(kv(s, 'a-cpu'))
        if b is None or b == c:
            why.append(f'B not running on another processor at the change: {s}')
        d = kv(s, 'tlb')
        if not (isinstance(d, str) and re.fullmatch(r'\+\d+', d) and int(d) >= 1):
            why.append(f'no shootdown counted: {s}')
    for s in prot:
        if kv(s, 'faulted') != 'yes' or kv(s, 'mprotect') != 0:
            why.append(f'B read on past PROT_NONE: {s}')
        elif isinstance(kv(s, 'latency-us'), int) and kv(s, 'latency-us') <= 1000:
            fast += 1
    for s in repl:
        # three reasons, each its own: B's SIGSEGV (`b-fault yes`: a fault on the page A replaced, refused when it was
        # routed although the new page was present by then; B's thread ends in its handler, so no count follows), a
        # stale read (a count above 0: B saw the old page after the new one was written), or no count at all
        if kv(s, 'b-fault') == 'yes':
            why.append(f'B took SIGSEGV on a page present at routing: {s}')
        elif isinstance(kv(s, 'stale'), int) and kv(s, 'stale') > 0:
            why.append(f'B read the old page after the new one was written: {s}')
        elif kv(s, 'stale') != 0:
            why.append(f'B never finished its reads of the new page: {s}')
        if kv(s, 'fixed') != 'yes':
            why.append(f'MAP_FIXED did not replace the page: {s}')
    if not TIMED:
        info.append(UNTIMED)
    if TIMED and prot and fast < 4:
        why.append(f'{fast} of {len(prot)} faults within 1 ms (4 at least)')
    info.append(f'protect latencies {[kv(s, "latency-us") for s in prot]} us')
    return why, info


# --- SMP-SIGNAL ----------------------------------------------------------------------------------
# --- a stop's report (pax#616) ---------------------------------------------------------------------------------
# SMP-SIGNAL's five stop rounds, each `stop R pid P status S stop-us U cont status C held yes|no resumed yes|no`: a
# SIGSTOP to a spinner on another processor, its stop status (WUNTRACED) and the time from the kill to it, the spins
# over the next 30 ms (`held`), SIGCONT and its status (WCONTINUED), the spins after (`resumed`). A test kernel also
# says each stop it decides: `testwords: stop pid P sig S running-elsewhere R resched-sent K`, the process's threads
# running on other processors when the stop was decided and the RESCHEDs the stop sent them (none as shipped).
STOP_ROUNDS = 5
DECIDED = re.compile(r'^testwords: stop pid (\d+) sig (\d+) running-elsewhere (\d+) resched-sent (\d+)$', re.M)


def decided(pid, sig):
    # the test kernel's decision lines for process `pid`'s stops by `sig`, in order: (running elsewhere, sent)
    return [(int(m[3]), int(m[4])) for m in DECIDED.finditer(text) if int(m[1]) == pid and int(m[2]) == sig]


def counted(pid, sig, want, what):
    # the counted fact: one decision line a stop, and its RESCHEDs sent equal to its threads running on other
    # processors whenever those are any (the plant stopreach sends none); [] when it holds
    if not isinstance(pid, int):
        return [f'{what}: the rounds name no single pid ({pid})']
    d = decided(pid, sig)
    if len(d) != want:
        return [f'{what}: {len(d)} decision lines for pid {pid} sig {sig}, want {want} (the test kernel\'s '
                f'`testwords: stop …` line, one a stop)']
    short = [(r, k) for r, k in d if r and k != r]
    if short:
        return [f'{what}: a stop sent {short[0][1]} RESCHEDs with {short[0][0]} of the process\'s threads running on other '
                f'processors ({len(short)} of {want} so): a thread reached only by its next tick']
    return []


def in_window(pid, n, sig=19):
    # which of a pid's n rounds were decided with a thread running on another processor (the test kernel's decision
    # lines, in order): only such a stop has a window to wait out; one decided with none running elsewhere is told at
    # once, rightly, since nothing of the process can run ring 3 before it parks
    d = decided(pid, sig) if isinstance(pid, int) else []
    return [i < len(d) and d[i][0] >= 1 for i in range(n)]


def stop_rounds(sig, late_us=None):
    # the five stop rounds of `sig` (SMP-SIGNAL's lines): (why, info, the rounds). `late_us`: the word's window in a
    # stop-late boot, every report of a stop decided with a thread running elsewhere (3 such rounds at least) at least
    # that long after its kill; else the timed bound, 4 of 5 within 2 ms where the timed bounds are held
    why, info = [], []
    stop = [s for s in sig if s.startswith('stop ')]
    if len(stop) != STOP_ROUNDS:
        why.append(f'stop rounds {len(stop)}, want {STOP_ROUNDS}')
    loose = [s for s in stop if 'held no' in s]
    if loose:
        why.append(f'SIGSTOP not held: the target spun on after its stop status: {loose[0]} ({len(loose)} of {len(stop)} so)')
    odd = [s for s in stop if kv(s, 'status') != '0x137f' or 'cont status 0xffff' not in s or 'resumed yes' not in s
           or 'held' not in s]
    if odd:
        why.append(f'stop and continue: {odd[0]}')
    us = [kv(s, 'stop-us') for s in stop]
    if late_us is not None:
        win = in_window(stop_pid(stop), len(stop))
        judged = [u for u, w in zip(us, win) if w]
        early = [u for u in judged if not isinstance(u, int) or u < late_us]
        if len(judged) < 3:
            why.append(f'{len(judged)} of {len(stop)} stops decided with a thread running elsewhere (3 at least): the '
                       f'window not reached')
        if early:
            why.append(f'a stop reported {early[0]} us after its kill, inside the word\'s {late_us} us ({len(early)} of '
                       f'{len(judged)} so): the report did not wait for the stop to take effect')
        if len(judged) < len(stop):
            info.append(f'{len(stop) - len(judged)} of {len(stop)} stops decided with nothing running elsewhere, told at '
                        f'once (not judged against the window)')
    elif TIMED:
        n = sum(1 for u in us if isinstance(u, int) and u <= 2000)
        if stop and n < 4:
            why.append(f'stop: {n} of {len(stop)} reported within 2 ms (4 at least): a stop that waited for a tick')
    info.append(f'stop reported after {us} us')
    return why, info, stop


def stop_pid(stop):
    pids = {kv(s, 'pid') for s in stop}
    return next(iter(pids)) if len(pids) == 1 else sorted(map(str, pids))


def say(row, why, info):
    if why:
        fail(row, '; '.join(why[:6]), info)
    else:
        ok(row, '; '.join(info))


def signal_check():
    why, info = [], []
    sig = lines('SMP-SIGNAL')
    usr1 = [s for s in sig if s.startswith('usr1 ')]
    kill = [s for s in sig if s.startswith('kill ')]
    tgk = [s for s in sig if s.startswith('tgkill ')]
    stop = [s for s in sig if s.startswith('stop ')]
    tst = [s for s in sig if s.startswith('tgkill-status ')]
    # the sleeper: a SIGUSR1 to a process whose main thread blocks it, which only its sleeping second thread may take
    # (tests/mpx3-threads' takers), sent while the main thread spins; then ten 5 ms apart with it asleep between
    slp = [s for s in sig if s.startswith('sleeper ')]
    ten = [s for s in sig if s.startswith('sleeper-ten round ')]
    sst = [s for s in sig if s.startswith('sleeper-status ')]
    if 'SMP-SIGNAL done' not in text or len(usr1) != 9 or len(kill) != 5 or len(tgk) != 9:
        why.append(f'usr1 {len(usr1)}, kill {len(kill)}, tgkill {len(tgk)}: want 9, 5, 9 and `SMP-SIGNAL done`')

    def elsewhere(s, who, me='p'):
        w, p = cpu(kv(s, f'{who}-cpu')), cpu(kv(s, f'{me}-cpu'))
        return w is not None and w != p

    for group, who, me in ((usr1, 'w', 'p'), (kill, 'w', 'p'), (tgk, 't', 'm')):
        away = [s for s in group if not elsewhere(s, who, me)]
        if away:
            why.append(f'the target not running on another processor when signalled: {away[0]} ({len(away)} so)')
    lost = [s for s in usr1 + tgk if not isinstance(kv(s, 'latency-us'), int)]
    if lost:
        why.append(f'a handler never ran: {lost[0]}')
    if any(kv(s, 'tid-ok') != 'yes' for s in tgk):
        why.append('tgkill handled on a thread it did not name')
    if any(kv(s, 'status') != '0x9' for s in kill):
        why.append(f'SIGKILL statuses {[kv(s, "status") for s in kill]}, want 0x9')
    # SIGSTOP held: in each of the five rounds the target's spins stand still for 30 ms after its stop status (`held
    # no`: it ran on after its parent was told), and in a test kernel each stop sent a RESCHED to every thread of the
    # process running on another processor (pax#616)
    sw, si, stop = stop_rounds(sig)
    why += sw
    info += si
    if DECIDED.search(text):
        why += counted(stop_pid(stop), 19, len(stop), 'SIGSTOP')
    else:
        info.append('the counted stop not asked (a shipped kernel says no decision line)')
    if tst and kv(tst[0], 'tgkill-status') != '0x0':
        why.append(f'the tgkill process ended {tst[0]}')
    if len(slp) != 30 or len(ten) != 20 or len(sst) != 1:
        why.append(f'sleeper {len(slp)}, sleeper-ten rounds {len(ten)}, sleeper-status {len(sst)}: want 30, 20, 1')
    if any(not isinstance(kv(s, 'latency-us'), int) for s in slp):
        why.append(f'a sleeping thread\'s handler never ran: {[s for s in slp if not isinstance(kv(s, "latency-us"), int)][0]}')
    if sst and kv(sst[0], 'sleeper-status') != '0x0':
        why.append(f'the sleeper process ended {sst[0]}')
    # step 5's witness: every processor a target was signalled on (not the sender's) took a RESCHED in the row
    rs = [s for s in sig if s.startswith('resched')]
    gains = {int(a): int(b) for a, b in re.findall(r'(\d+):(\d+)', rs[0])} if rs else {}
    targets = sorted({cpu(kv(s, f'{who}-cpu')) for group, who, me in ((usr1, 'w', 'p'), (kill, 'w', 'p'), (tgk, 't', 'm'))
                      for s in group if elsewhere(s, who, me)} - {None})
    quiet = [c for c in targets if gains.get(c, 0) <= 0]
    if targets and (not rs or quiet):
        why.append(f'the target processors {quiet or targets} took no RESCHED across the row (the raise paths\' RESCHED): '
                   f'`resched` gains {gains if rs else "missing"}')
    elif rs:
        info.append(f'RESCHEDs taken across the row: {gains}')
    if not TIMED:
        info.append(UNTIMED)
    if TIMED:
        for name, group, need in (('usr1', usr1, 8), ('kill', kill, 4), ('tgkill', tgk, 8)):
            n = sum(1 for s in group if isinstance(kv(s, 'latency-us'), int) and kv(s, 'latency-us') <= 2000)
            if group and n < need:
                why.append(f'{name}: {n} of {len(group)} within 2 ms ({need} at least)')
        # the sleeper woken where it can run, judged on its distribution: every one within 5 ms (the takers' send
        # interval: a wake later than that is a SIGUSR1 still pending when the next comes) and 27 of 30 within 2 ms
        lat = [kv(s, 'latency-us') for s in slp if isinstance(kv(s, 'latency-us'), int)]
        if lat and max(lat) > 5000:
            why.append(f'sleeper: the worst {max(lat)} us, beyond the 5 ms between the takers\' sends: a sleeping thread woken late')
        n = sum(1 for x in lat if x <= 2000)
        if slp and n < 27:
            why.append(f'sleeper: {n} of {len(slp)} within 2 ms (27 at least): a sleeping thread woken late')
    for name, group in (('usr1', usr1), ('kill', kill), ('tgkill', tgk), ('sleeper', slp)):
        info.append(f'{name} latencies {[kv(s, "latency-us") for s in group]} us')
    lat = [kv(s, 'latency-us') for s in slp if isinstance(kv(s, 'latency-us'), int)]
    if lat:
        info.append(f'the sleeper\'s worst {max(lat)} us')
    if ten:
        # ten sent 5 ms apart, twenty rounds, each with the worst send-to-handler time and the kernel's signal counts
        # across it (set, merged into one pending, taken, sleeps entered with one pending). A pending signal ends the
        # sleeper's interruptible sleep at once, so each is handled long before the next is sent and none merges: a
        # round short of ten, or one handled 5 ms or more after its send, is a wake the kernel lost (held under the
        # timed bounds, printed otherwise)
        bad = [s for s in ten if kv(s, 'taken') != 10 or not isinstance(kv(s, 'worst-us'), int) or kv(s, 'worst-us') > 5000]
        if TIMED and bad:
            s0 = bad[0]
            why.append(f'sleeper round {kv(s0, "round")}: taken {kv(s0, "taken")} of ten, the worst {kv(s0, "worst-us")} us, '
                       f'merged {kv(s0, "merged")}, sleeps entered with one pending {kv(s0, "slept-pending")} ({len(bad)} rounds so)')
        tot = {k: sum(kv(s, k) for s in ten if isinstance(kv(s, k), int)) for k in ('set', 'merged', 'took', 'slept-pending')}
        info.append(f'the sleeper took ten of ten in {sum(1 for s in ten if kv(s, "taken") == 10)} of {len(ten)} rounds '
                    f'(taken {[kv(s, "taken") for s in ten]}, worst {[kv(s, "worst-us") for s in ten]} us); the kernel: '
                    f'set {tot["set"]}, merged {tot["merged"]}, took {tot["took"]}, sleeps entered with one pending {tot["slept-pending"]}')
    return why, info


# --- SMP-EXIT ----------------------------------------------------------------------------------
def exit_check(n):
    why, info = [], []
    ex = lines('SMP-EXIT')
    grp = [s for s in ex if s.startswith('group ')]
    exe = [s for s in ex if s.startswith('exec ')]
    kids = [s for s in ex if s.startswith('exec-child ')]
    if 'SMP-EXIT done' not in text or len(grp) != 4 or len(exe) != 5:
        why.append(f'{len(grp)} group and {len(exe)} exec rounds, want 4 and 5, and `SMP-EXIT done`')
    want = min(4, n)
    for k, s in enumerate(grp):
        st = '0x700' if k < 2 else '0x800'
        if kv(s, 'status') != st:
            why.append(f'group round {k}: status {kv(s, "status")}, want {st}')
        if kv(s, 'running') != want:
            why.append(f'group round {k}: {kv(s, "running")} of its 4 threads seen running at once, want {want}')
    for k, s in enumerate(exe):
        if kv(s, 'status') != '0x900':
            why.append(f'exec round {k}: status {kv(s, "status")}, want 0x900 (the new program\'s exit)')
        if k and kv(s, 'running') != want:
            why.append(f'exec round {k}: {kv(s, "running")} of 4 seen running at once, want {want}')
    if len(kids) != len(exe):
        why.append(f'{len(kids)} exec-child lines for {len(exe)} execs')
    # each round read once its threads were off every processor and a wait4 with no child had run the kernel's reap,
    # which frees the space an exec parked while an ended sibling's processor still held it (kernel/sched's
    # leave_space) and the siblings' stacks the departure rule put off: the frames the round's own wait4 may leave out
    keys = ('rss-kb', 'waited-kb', 'settled-kb', 'settle-ms', 'left')
    missing = [k for k, s in enumerate(exe) if not all(isinstance(kv(s, x), int) for x in keys)]
    if missing:
        why.append(f'exec round {missing[0]}: no settled MemFree reading (`settled-kb`, `left`)'
                   + (f', nor in rounds {missing[1:]}' if len(missing) > 1 else ''))
    for k, s in enumerate(exe):
        if k not in missing and kv(s, 'left'):
            why.append(f'exec round {k}: {kv(s, "left")} of its threads still current on a processor '
                       f'{kv(s, "settle-ms")} ms after its wait4')
    fr = [s for s in ex if s.startswith('frames-kb ')]
    if not fr or not isinstance(kv(fr[0], 'before'), int) or not isinstance(kv(fr[0], 'after'), int) \
            or kv(fr[0], 'before') == 0 or kv(fr[0], 'after') < kv(fr[0], 'before') - 64:
        why.append(f'MemFree around the four exec rounds: {fr[0] if fr else "no line"} (within 64 kB, each read once settled)')
    if exe and not missing and fr:
        info.append(f'MemFree before {kv(fr[0], "before")} kB, after {kv(fr[0], "after")} kB, each read once the round\'s '
                    f'threads were off every processor and a reap had run (settled in at most '
                    f'{max(kv(s, "settle-ms") for s in exe)} ms); given back by each round\'s settle '
                    f'{[kv(s, "settled-kb") - kv(s, "waited-kb") for s in exe]} kB; the group\'s VmRSS before each exec '
                    f'{[kv(s, "rss-kb") for s in exe]} kB')
    st = [s for s in ex if s.startswith('stopped')]
    if st != ['stopped none']:
        why.append(f'processors stopped: {st}')
    return why, info


# --- SMP-WAIT ----------------------------------------------------------------------------------
def wait_check(n):
    why = []
    w = lines('SMP-WAIT')
    s = next((x for x in w if x.startswith('statuses ')), None)
    if 'SMP-WAIT done' not in text or s is None:
        return ['no SMP-WAIT line, or no `SMP-WAIT done`'], []
    if kv(s, 'right') != 16:
        why.append(f'{kv(s, "right")} of 16 statuses right')
    share = []
    if not isinstance(kv(s, 'cpu-us'), int) or kv(s, 'cpu-us') < 0.8 * kv(s, 'expected-us'):
        low = f'the children\'s CPU {kv(s, "cpu-us")} us against {kv(s, "expected-us")} us of work (0.8 at least)'
        if TIMED or not isinstance(kv(s, 'cpu-us'), int):
            why.append(low)
        else:
            share = [f'{low}; {SHARES}']
    seen = [int(x) for x in str(kv(s, 'cpus')).split(',') if x.isdigit()]
    need = max(2, min(n, 16) - 1)
    # the processors the children ran on, by the kernel's own ring-3 ticks gained while they ran: two ticks at least
    # (a child's shortest work is 20 ms; the sampler and the parent run ring 3 for microseconds a wake, so either may
    # take a stray tick). The sampler's list stays as INFO: it never sees a child on the processor it runs on itself.
    ut = next((x for x in w if x.startswith('user-ticks')), None)
    if ut is None:
        why.append('no SMP-WAIT user-ticks line (the kernel\'s per-processor ring-3 ticks around the children)')
        return why, [f'children seen on {seen} (the sampler)']
    gains = {int(i): d for i, d in re.findall(r' (\d+):(\S+)', ut)}
    ran = [i for i in range(n) if re.fullmatch(r'\+\d+', gains.get(i, '-')) and int(gains[i]) >= 2]
    missed = [i for i in range(n) if i not in ran]
    if len(ran) < need:
        why.append(f'the children ran on {len(ran)} processors by the kernel\'s ring-3 ticks, want {need} at least')
    info = f'the children ran on {len(ran)} of {n} processors by the kernel\'s ring-3 ticks, missed {missed or "none"}' \
           f' (ticks {" ".join(f"{i}:{gains.get(i, chr(45))}" for i in range(n))}); the sampler saw {seen}'
    # what settles a starved processor: the RESCHEDs each took while the children ran (share() sends one to the
    # lowest-numbered idle processor with none in flight), where the sampler sat, and how often each one idled
    rs = next((x for x in w if x.startswith('resched')), None)
    if rs:
        took = dict(re.findall(r' (\d+):(\S+)', rs))
        info += f'; RESCHEDs taken {" ".join(f"{i}:{took.get(str(i), chr(45))}" for i in range(n))}'
    sm = next((x for x in w if x.startswith('samples ')), None)
    if sm:
        on = [int(x) for x in str(kv(sm, 'sampler-on')).split(',') if x.isdigit()]
        idle = dict(re.findall(r' (\d+):(\d+)', sm.split(' idle', 1)[1] if ' idle' in sm else ''))
        info += (f'; the sampler sat on {on} in {kv(sm, "samples")} samples; idle in samples'
                 f' {" ".join(f"{i}:{idle.get(str(i), chr(45))}" for i in range(n))}')
    return why, share + [info]


# --- the kinds ---------------------------------------------------------------------------------
p0 = proc('start')
if a.kind == 'rows':
    gate = None if p0 and p0['active'] == N and p0['started'] == N else \
        f'active {p0["active"] if p0 else None} of {N} (started {p0["started"] if p0 else None}): one processor runs threads'
    checks = [('SMP-ACTIVE', lambda: (active_facts(p0, N, N, True), [])), ('SMP-RUN', lambda: run_check(N, 3)),
              ('SMP-TLB', tlb_check), ('SMP-SIGNAL', signal_check), ('SMP-EXIT', lambda: exit_check(N)),
              ('SMP-WAIT', lambda: wait_check(N))]
    bad = bad_lines()
    for row, check in checks:
        why, info = check()
        if bad and row in ('SMP-EXIT', 'SMP-RUN'):
            why.append(f'the kernel said: {bad[:3]}')
        if gate and row != 'SMP-ACTIVE':
            fail(row, gate, why + info)
        elif why:
            fail(row, '; '.join(why[:6]), info)
        else:
            ok(row, '; '.join(info) if info else f'{N} processors run threads')
elif a.kind == 'stress':
    why = []
    gate = p0 and p0['active'] == N and p0['started'] == N
    if not gate:
        why.append(f'active {p0["active"] if p0 else None} of {N}: one processor runs threads')
    lk = lines('SMP-LOCK')
    names = [('forkwait', i) for i in range(4)] + [('pipe', i) for i in range(2)] + [('futex', i) for i in range(2)]
    for name, i in names:
        s = next((x for x in lk if re.match(rf'{name} {i} ', x)), None)
        if s is None or kv(s, 'wrong') != 0 or not kv(s, 'rounds'):
            why.append(f'{name} {i}: {s or "no line"}')
    s = next((x for x in lk if x.startswith('churn ')), None)
    if s is None or kv(s, 'wrong') != 0 or not kv(s, 'ops') or not kv(s, 'reader-reads'):
        why.append(f'churn: {s or "no line"}')
    s = next((x for x in lk if x.startswith('kill ')), None)
    if s is None or kv(s, 'lost') != 0 or not kv(s, 'sent') or kv(s, 'got') != kv(s, 'sent'):
        why.append(f'kill: {s or "no line"}')
    hung = [x for x in lk if x.startswith('component ') and ' hung ' in x]
    if hung:
        why.append(f'components hung past the deadline: {hung}')
    comp = [x for x in lk if x.startswith('component ') and ' hung ' not in x]
    if len(comp) != 10 or any(kv(x, 'status') != '0x0' for x in comp):
        why.append(f'component statuses: {[kv(x, "status") for x in comp]}')
    ut = next((x for x in lk if x.startswith('user-ticks')), '')
    gains = {int(i): d for i, d in re.findall(r' (\d+):(\S+)', ut)}
    idle = [i for i in range(N) if not re.fullmatch(r'\+\d+', gains.get(i, '-')) or int(gains[i]) < 1]
    if idle:
        why.append(f'processors {idle} gained no ring-3 tick in the stress: {gains}')
    if 'SMP-LOCK done' not in text:
        why.append('no `SMP-LOCK done` (the probe or the kernel stopped inside the stress)')
    bad = bad_lines()
    if bad:
        why.append(f'the kernel said: {bad[:3]}')
    if why:
        fail('SMP-LOCK', why[0], why[1:])
    else:
        ok('SMP-LOCK', f'ten processes, every count right; ring-3 ticks {gains}')
elif a.kind.startswith('end-'):
    why = []
    how = a.kind[4:]
    # end-nooff (a test build, `pax.nopoweroff`): root asks power-off, which is not done; the end halts, every
    # application processor already stopped (SMP-END-NOOFF)
    erow = 'SMP-END-NOOFF' if how == 'nooff' else 'SMP-END'
    if how == 'nooff' and 'poweroff: not done (pax.nopoweroff, a test kernel)' not in text:
        why.append('no `poweroff: not done (pax.nopoweroff, a test kernel)` line')
    want = STOP_LINE.format(n=N - 1)
    tl = text.splitlines()
    at = [i for i, x in enumerate(tl) if x == want]
    the_end = [i for i, x in enumerate(tl) if x.startswith('PAX: the end:')]
    end_line = [i for i, x in enumerate(tl) if re.match(r'^user: \S+ pid \d+ reboot\(2\): ', x)]
    sp = next((x for x in lines('SMP-END') if x.startswith('spinners ')), None)
    seen = [int(x) for x in str(kv(sp, 'cpus') if sp else '').split(',') if x.isdigit()]
    if len(seen) < N - 1:
        why.append(f'spinners seen running on {seen} before the end, want {N - 1} processors at least')
    if len(at) != 1:
        why.append(f'{len(at)} lines {want!r}, want one')
    elif not end_line or not (at[0] < end_line[0]) or (the_end and not the_end[-1] < at[0]):
        why.append(f'the stop line at {at[0]}, `PAX: the end:` at {the_end}, the end\'s line at {end_line}: want after '
                   'the first, before the second')
    if how in ('halt', 'nooff'):
        ds = [parse_dump(d) for d in dumps()]
        last = ds[-1] if ds else {}
        wrong = [(k, hex(c.get('rip') or 0), c.get('hlt'), hex(c.get('rfl') or 0)) for k, c in sorted(last.items())
                 if k and not (c.get('hlt') == 1 and c.get('rfl') is not None and not c['rfl'] & 0x200
                               and (c.get('rip') or 0) >= KERNEL)]
        if not ds or len(last) != N or wrong:
            why.append(f'application processors not halted with interrupts off in the kernel: {wrong or len(last)}')
    elif a.qemu_status != 0:
        why.append(f'QEMU ended with status {a.qemu_status} (0: the machine {"powered off" if how == "poweroff" else "reset"})')
    bad = bad_lines(ending=True)
    if bad:
        why.append(f'the kernel said: {bad[:3]}')
    if why:
        fail(erow, why[0], why[1:])
    else:
        ok(erow, f'{want}, between the processes\' end and the end\'s line ({how})')
elif a.kind in ('panic', 'panic2'):
    # a test build's `pax.panictest=1|2`: one test panic, or two at once (one owns it, the other says one line);
    # every processor halted with interrupts off in the last dump (gated under KVM; printed under TCG)
    row = 'SMP-PANIC-STOP' if a.kind == 'panic' else 'SMP-PANIC-TWO'
    why, info = [], []
    # the two lines' texts, not whole lines: kernel/panic's print token serializes the panicking processors' lines,
    # but a token wait past its bound, or a lock holder's line in progress, can put bytes beside them; each text must
    # still be there whole, exactly once (a text broken by another's bytes is red)
    firsts = re.findall(r'PANIC testwords: a test panic, cpu ', text)
    seconds = re.findall(r"\(a second panic, cpu \d+'s first\): testwords: a test panic", text)
    want2 = 1 if a.kind == 'panic2' else 0
    # pax#594: under `pax.panictest=2` the two targets of op 3 meet before either panics (the test form's rendezvous),
    # so neither panic's STOP can take the other's unread op 3; a target whose bound passes panics alone and says so.
    # Under TCG a vCPU can be off its host CPU that long: printed there, one panic read; red under KVM
    alone = re.findall(r'testwords: a test panic alone \(the other target was not in within \d+ ms\), cpu ', text)
    if 'SMP-PANIC spinners' not in text:
        why.append('the spinners never started')
    # pax#594: `pax.panicslow=MS` (the test kernel's start line says it) holds CPU 1 busy, interrupts off, while op 3
    # comes: the race the rendezvous closes, made certain; the boot must say it was forced
    if re.search(r'^testwords: pax\.panicslow=', text, re.M) and not re.search(
            r'^testwords: panicslow: cpu 1 busy \d+ ms, interrupts off; op 3 to cpus 1 and 2$', text, re.M):
        nf = re.search(r'^testwords: panicslow: not forced.*$', text, re.M)
        why.append(f'pax.panicslow given, {nf[0] if nf else "and no `testwords: panicslow` line"}')
    if alone and not TIMED:
        # one target alone: it owns the machine (and the other, if it read its op later, is a second panic), or the
        # other owns it and it is the second; either way one owner's text, one alone, at most one second
        owners = re.findall(r'PANIC testwords: a test panic(?:, cpu | alone \()', text)
        info.append(f'the rendezvous timed out, one test panic alone (printed, not gated: {UNTIMED})')
        if len(alone) != 1 or len(owners) != 1 or len(seconds) > 1:
            why.append(f'{len(owners)} owner, {len(alone)} alone and {len(seconds)} second test panics, want one '
                       f'owner and one alone')
    else:
        if alone:
            why.append(f'the rendezvous timed out under KVM: {len(alone)} test panic(s) alone')
        if len(firsts) != 1 or len(seconds) != want2:
            why.append(f'{len(firsts)} first and {len(seconds)} second test panics, want 1 and {want2}')
    late = re.findall(r'^cpus: cpu \d+ did not stop for the panic$', text, re.M)
    ds = [parse_dump(d) for d in dumps()]
    last = ds[-1] if ds else {}
    wrong = [(k, hex(c.get('rip') or 0), c.get('hlt'), hex(c.get('rfl') or 0)) for k, c in sorted(last.items())
             if not (c.get('hlt') == 1 and c.get('rfl') is not None and not c['rfl'] & 0x200 and (c.get('rip') or 0) >= KERNEL)]
    facts = f'late {late or "none"}; not halted with interrupts off: {wrong or ("none" if ds else "no dumps")}'
    if TIMED:
        if late:
            why.append(f'processors late for the panic\'s stop: {late}')
        if not ds or len(last) != N or wrong:
            why.append(f'not every processor halted with interrupts off: {wrong or len(last)}')
    else:
        info.append(f'{UNTIMED}; {facts}')
    if why:
        fail(row, why[0], why[1:] + info)
    elif alone and not TIMED:
        ok(row, f'the rendezvous timed out, one test panic alone and {len(seconds)} second (printed, not gated: '
                f'{UNTIMED})')
    else:
        ok(row, f'{1 + want2} test panic{"s" if want2 else ""}, one owner; every processor stopped, interrupts off')
elif a.kind == 'panicbusy':
    # amendment 15: a panic's STOP while an off-lock requester (B) waits on a processor busy under the kernel lock (A):
    # B's wait must answer its own STOP (B stopped, never named late) and count a STOPPED target as answered (no second
    # panic `did not answer a shootdown` once A answers the STOP that overwrote B's request)
    row = 'MEM-PANIC-STOP'
    why, info = [], []
    pb = re.search(r'^testwords: panicbusy: cpu (\d+) busy under the kernel lock, interrupts off; a request waits on it '
                   r'from cpu (\d+); op 3 to cpu (\d+)$', text, re.M)
    late = [int(k) for k in re.findall(r'^cpus: cpu (\d+) did not stop for the panic$', text, re.M)]
    if not pb:
        nf = re.search(r'^testwords: panicbusy: .*$', text, re.M)
        why.append(f'not forced: {nf[0]}' if nf else 'no `testwords: panicbusy` line (the slow call never ran under '
                                                     '`pax.panicbusy`)')
    else:
        ca, cb, cc = (int(x) for x in pb.groups())
        if cb in late:
            why.append(f'the requester, cpu {cb}, did not stop for the panic: its wait for cpu {ca} (busy under the '
                       f'kernel lock) did not answer its own STOP')
        seconds = re.findall(r'^.*\(a second panic, cpu \d+\'s first\).*$', text, re.M)
        if seconds:
            why.append(f'a second panic: {seconds[0]}')
        if 'did not answer a shootdown' in text and not seconds:
            why.append('`did not answer a shootdown` said')
        firsts = re.findall(r'PANIC testwords: a test panic, cpu ', text)
        if len(firsts) != 1:
            why.append(f'{len(firsts)} test panics, want 1 (op 3 to cpu {cc})')
        if not re.search(r'^panic: halt$', text, re.M):
            why.append('no `panic: halt`')
        others = [k for k in late if k not in (ca, cb)]
        ds = [parse_dump(d) for d in dumps()]
        last = ds[-1] if ds else {}
        wrong = [(k, hex(c.get('rip') or 0), c.get('hlt'), hex(c.get('rfl') or 0)) for k, c in sorted(last.items())
                 if not (c.get('hlt') == 1 and c.get('rfl') is not None and not c['rfl'] & 0x200
                         and (c.get('rip') or 0) >= KERNEL)]
        facts = (f'the busy cpu {ca} {"late, as it may be (it answers when its call ends)" if ca in late else "stopped"}; '
                 f'other late {others or "none"}; not halted with interrupts off: {wrong or ("none" if ds else "no dumps")}')
        if TIMED:
            if others:
                why.append(f'processors late for the panic\'s stop: {others}')
            if not ds or len(last) != N or wrong:
                why.append(f'not every processor halted with interrupts off: {wrong or len(last)}')
        else:
            info.append(f'{UNTIMED}; {facts}')
    if why:
        fail(row, why[0], why[1:] + info)
    else:
        ok(row, f'the panic\'s STOP met cpu {cb}\'s wait for cpu {ca}, busy under the kernel lock: cpu {cb} stopped, no '
                f'second panic; {facts}')
elif a.kind == 'stop-plain':
    # pax#616: the test kernel, no word. SMP-SIGNAL's five stop rounds with the counted fact; SMP-STOP-TTY, the
    # terminal's background rule on a background process of three threads (two spinning, the main one reading the
    # terminal for SIGTTIN, then writing it under TOSTOP for SIGTTOU), its status, held and its counted stop
    sig = lines('SMP-SIGNAL')
    why, info, stop = stop_rounds(sig)
    why += counted(stop_pid(stop), 19, len(stop), 'SIGSTOP')
    if 'SMP-SIGNAL done' not in text:
        why.append('no `SMP-SIGNAL done`')
    bad = bad_lines(ending=True)
    if bad:
        why.append(f'the kernel said: {bad[:3]}')
    say('SMP-SIGNAL', why, info)
    tty = [s for s in lines('SMP-STOP-TTY') if s.startswith('round ')]
    why, info = [], []
    if [kv(s, 'sig') for s in tty] != [21, 22] or 'SMP-STOP-TTY done' not in text:
        why.append(f'rounds by signals {[kv(s, "sig") for s in tty]}, want SIGTTIN then SIGTTOU (21, 22) and '
                   '`SMP-STOP-TTY done`')
    for s in tty:
        g = kv(s, 'sig')
        if not isinstance(g, int):
            continue
        if kv(s, 'status') != f'0x{(g << 8) | 0x7f:x}' or 'resumed yes' not in s:
            why.append(f'signal {g}: the stop and continue {s}')
        if 'held yes' not in s:
            why.append(f'signal {g}: not held, a thread of the background process ran on after its stop status: {s}')
        why += counted(kv(s, 'pid'), g, 1, f'signal {g}')
        d = decided(kv(s, 'pid'), g) if isinstance(kv(s, 'pid'), int) else []
        info.append(f'signal {g}: {s}' + (f'; decided with {d[0][0]} threads running elsewhere, {d[0][1]} RESCHEDs sent'
                                          if d else ''))
    say('SMP-STOP-TTY', why, info)
elif a.kind == 'stop-late':
    # pax#616: the test kernel given `pax.stoplate=MS`: a stopped process's running threads stay running MS ms. The
    # report waits for the stop to take effect: SMP-SIGNAL-LATE's five rounds held, each reported at least MS ms after
    # its kill, with the counted fact; SMP-STOP-SEAM, /proc's state letter and wait4(WNOHANG|WUNTRACED) inside the
    # window (`T` and 0: decided, not yet told; Linux shows the same pair, 883 of 2000 in the pool's reading); and
    # SMP-STOP-CONT, a SIGCONT inside the window telling the parent nothing (no SIGCHLD, nothing for waitid), as Linux
    # told nothing in 2000 of 2000 back-to-back rounds (from-hasu/p616/stopcont.out, variant A)
    word = re.search(r'^testwords: pax\.stoplate=(\d+) ms', text, re.M)
    late = int(word[1]) * 1000 if word else 20000
    sig = lines('SMP-SIGNAL')
    why, info, stop = stop_rounds(sig, late_us=late)
    if not word:
        why.insert(0, 'no `testwords: pax.stoplate=MS ms` line: the word did not act (unforced)')
    why += counted(stop_pid(stop), 19, len(stop), 'SIGSTOP')
    bad = bad_lines(ending=True)
    if bad:
        why.append(f'the kernel said: {bad[:3]}')
    say('SMP-SIGNAL-LATE', why, info)
    seam = [s for s in lines('SMP-STOP-SEAM') if s.startswith('round ')]
    why, info = [], []
    if len(seam) != 3 or 'SMP-STOP-SEAM done' not in text:
        why.append(f'seam rounds {len(seam)}, want 3 and `SMP-STOP-SEAM done`')
    win = in_window(stop_pid(seam), len(seam))
    if sum(win) < 2:
        why.append(f'{sum(win)} of {len(seam)} seam rounds decided with a thread running elsewhere (2 at least)')
    for s, w in zip(seam, win):
        if w and (kv(s, 'at-once') != 'T' or kv(s, 'wait') != 0):
            why.append(f'inside the window /proc said {kv(s, "at-once")} and wait4 {kv(s, "wait")}: want T and 0 (the '
                       f'stop decided, its report not yet made): {s}')
        if kv(s, 'reported') != 'T' or kv(s, 'status') != '0x137f':
            why.append(f'once reported: /proc {kv(s, "reported")}, status {kv(s, "status")}, want T and 0x137f: {s}')
    info.append('the window: ' + '; '.join(seam))
    say('SMP-STOP-SEAM', why, info)
    cont = [s for s in lines('SMP-STOP-CONT') if s.startswith('round ')]
    why, info = [], []
    if len(cont) != 3 or 'SMP-STOP-CONT done' not in text:
        why.append(f'continue rounds {len(cont)}, want 3 and `SMP-STOP-CONT done`')
    win = in_window(stop_pid(cont), len(cont))
    if sum(win) < 2:
        why.append(f'{sum(win)} of {len(cont)} continue rounds decided with a thread running elsewhere (2 at least)')
    for s, w in zip(cont, win):
        if w and (kv(s, 'sigchld') != 'none' or kv(s, 'waitid') != 'none'):
            why.append(f'a SIGCONT inside the window told the parent: SIGCHLD {kv(s, "sigchld")}, waitid {kv(s, "waitid")}'
                       f' (Linux tells nothing): {s}')
    info.append('; '.join(cont))
    say('SMP-STOP-CONT', why, info)
elif a.kind == 'owncall':
    say('SMP-ACTIVE', active_facts(p0, N, N, True), [])
    evidence=runpy.run_path(str(pathlib.Path(__file__).with_name('owncall-runtime.py')))['evaluate'](text,N)
    if a.halted==0:evidence['MEM-OWNCALL-COPY'].append('guest boot exceeded its bound')
    for row,why in evidence.items():
        if why is None:not_asked([row], 'small CPU count: no forced shared-mm own-space call claim')
        else:say(row,why,['each table call: its result and effect, its pre-effect wait by its own key, raw restart counters, ended in place by its group'])
elif a.kind == 'acct':
    # px259 (Car 3a): the deferred charge (tests/mpx6-smp.d/acct-runtime.py)
    say('SMP-ACTIVE', active_facts(p0, N, N, True), [])
    ac = runpy.run_path(str(pathlib.Path(__file__).with_name('acct-runtime.py')))
    for row, why in ac['evaluate'](text).items():
        if not a.halted or bad_lines():
            why.append('timeout or unexpected kernel diagnostic')
        say(row, why, [ac['info'](text)])
elif a.kind == 'rp3b':
    # px259 (Car 3b): the return permit through the dispatch's test answer (tests/mpx6-smp.d/rp3b-runtime.py)
    say('SMP-ACTIVE', active_facts(p0, N, N, True), [])
    rp = runpy.run_path(str(pathlib.Path(__file__).with_name('rp3b-runtime.py')))
    for row, why in rp['evaluate'](text).items():
        if not a.halted or bad_lines():
            why.append('timeout or unexpected kernel diagnostic')
        say(row, why, [rp['info'](text)])
    mc = runpy.run_path(str(pathlib.Path(__file__).with_name('memcall-runtime.py')))
    why, what = mc['back'](text)
    if not a.halted or bad_lines():
        why.append('timeout or unexpected kernel diagnostic')
    say(mc['BACK'], why, [what])
    wo = runpy.run_path(str(pathlib.Path(__file__).with_name('worder-runtime.py')))
    for row, why in wo['evaluate'](text).items():
        if not a.halted or bad_lines():
            why.append('timeout or unexpected kernel diagnostic')
        say(row, why, [wo['info'](text)])
elif a.kind == 'clock':
    # the clock answer: clock_gettime, time and gettimeofday before the kernel lock (tests/mpx6-smp.d/clock-runtime.py)
    say('SMP-ACTIVE', active_facts(p0, N, N, True), [])
    cl = runpy.run_path(str(pathlib.Path(__file__).with_name('clock-runtime.py')))
    shown = cl['printed'](text, N, UNTIMED)
    for row, why in cl['evaluate'](text, N, UNTIMED).items():
        if why is None:
            not_asked([row], 'one processor: no sibling unmaps the page beside the reader')
            continue
        if not a.halted or bad_lines():
            why.append('timeout or unexpected kernel diagnostic')
        say(row, why, shown.get(row, []) + [cl['info'](text)])
    # the wake answer, after them in the same boot (tests/mpx6-smp.d/fwake-runtime.py)
    fw = runpy.run_path(str(pathlib.Path(__file__).with_name('fwake-runtime.py')))
    for row, why in fw['evaluate'](text, N).items():
        if not a.halted or bad_lines():
            why.append('timeout or unexpected kernel diagnostic')
        say(row, why, [fw['info'](text)])
elif a.kind in ('readoff', 'readfast'):
    # a file read with no kernel lock held, a staged reader's or the kernel's own (tests/mpx6-smp.d/readoff-runtime.py)
    say('SMP-ACTIVE', active_facts(p0, N, N, True), [])
    ro = runpy.run_path(str(pathlib.Path(__file__).with_name('readoff-runtime.py')))
    for row, why in ro['evaluate'](text, not a.halted or bool(bad_lines()), a.kind == 'readfast').items():
        say(row, why, [ro['info'](text, row)])
    if a.kind == 'readfast':
        pair = runpy.run_path(str(pathlib.Path(__file__).with_name('pair-dispatch.py')))
        say('PAIR-MIX', *pair['mix'](text, not a.halted or bool(bad_lines())))
elif a.kind == 'remap':
    say('SMP-ACTIVE', active_facts(p0, N, N, True), [])
    rm = runpy.run_path(str(pathlib.Path(__file__).with_name('remap-runtime.py')))
    evidence, timing = rm['evaluate'](text, KVM)
    if timing:
        print('INFO MM-MREMAP-HOLD ' + timing)
    for row, why in evidence.items():
        if not a.halted or bad_lines():
            why.append('timeout or unexpected kernel diagnostic')
        say(row, why, ['all marked calls and controls observed'])
elif a.kind == 'rsscheck':
    # The resident count's check. The test kernel given `pax.rsscheck` walks a space's tables at every read of the
    # resident count kernel/paging keeps (each place the walk was the count before: a lowering call's peak, getrusage,
    # /proc status and stat, exec, a reap) and at every free of a space (the present leaves it finds), and stops by
    # name at a difference (`PANIC testwords: rsscheck MISMATCH ...`, both figures in its value). The probe (rss-probe.h) takes every
    # path that makes a user page present or takes one away, a step at a time, each step's `SMP-RSS step NAME ok`
    # followed by the kernel's running counts. Green: every step ok and in order, each step's comparisons above the
    # step before's (each reached a read of the count), at least RSS_MIN_CMP comparisons and RSS_MIN_FREES frees in
    # all, no difference, no panic, the probe's end. A boot without the word's line is not a reading.
    row = 'MEM-RSS-CHECK'
    why, info = [], []
    if RSS_WORD not in text:
        no_reading(row, f'no `{RSS_WORD}` line: not a test kernel given pax.rsscheck')
    else:
        events = []
        for m in re.finditer(r'^(?:SMP-RSS step (\S+) (ok|bad.*)|testwords: rsscheck comparisons (\d+) frees (\d+) '
                             r'mismatches (\d+))$', text, re.M):
            events.append(('step', m[1], m[2]) if m[1] else ('report', int(m[3]), int(m[4]), int(m[5])))
        named = [ln.strip() for ln in re.findall(r'^PANIC (?:cpu \d+ .*: )?testwords: rsscheck MISMATCH .*$', text, re.M)]
        if named:
            why.append(f'the kernel found a difference: {named[0]}')
        pan = bad_lines()
        if pan and not named:
            why.append(f'the kernel said: {pan[0][:300]}')
        seen, last, after = [], None, {}
        for i, e in enumerate(events):
            if e[0] == 'step':
                seen.append(e[1])
                nxt = events[i + 1] if i + 1 < len(events) else None
                after[e[1]] = (e[2], nxt[1:] if nxt and nxt[0] == 'report' else None)
        reports = [e[1:] for e in events if e[0] == 'report']
        if not named and seen != RSS_STEPS:
            done = [st for st in RSS_STEPS if st in seen]
            why.append(f'steps said {len(seen)} of {len(RSS_STEPS)}' + (f', the last {seen[-1]}' if seen else '') +
                       ('' if seen == done else ', out of order'))
        prev = reports[0][0] if reports and events and events[0][0] == 'report' else 0
        for st in RSS_STEPS:
            if st not in after:
                continue
            status, rep = after[st]
            if status != 'ok':
                why.append(f'step {st}: {status}')
            if rep is None:
                why.append(f'step {st}: no count line after it')
                continue
            if rep[0] <= prev:
                why.append(f'step {st}: {rep[0]} comparisons, not above the {prev} before it (no read of the count compared)')
            prev = rep[0]
        if reports:
            cmp_n, frees, miss = reports[-1]
            info.append(f'{cmp_n} reads of the count compared with the walk and {frees} frees, {miss} differences')
            if miss:
                why.append(f'{miss} differences counted')
            if cmp_n < RSS_MIN_CMP:
                why.append(f'{cmp_n} comparisons, at least {RSS_MIN_CMP} wanted')
            if frees < RSS_MIN_FREES:
                why.append(f'{frees} frees compared, at least {RSS_MIN_FREES} wanted')
        else:
            why.append('no `testwords: rsscheck comparisons` line')
        if 'SMP-RSS done' not in text and not named:
            why.append('no `SMP-RSS done` line')
        info.append(f'steps {" ".join(RSS_STEPS)}')
        say(row, why, info)
elif a.kind == 'stackgive':
    # pax#1109: a processor that has switched threads stands on the outgoing thread's kernel stack until boot/isr.S loads
    # the incoming one's. A wait for a busy mm word made there gives the kernel lock back, and another processor may then
    # resume the outgoing thread, or free its stack, under this one. The test kernel counts, right before every give for
    # a wait, where the processor stands: STACK-GIVE wants no give on another thread's stack. No give is also what a boot
    # that forced nothing shows, so each shape wants SG_FORCED forced cases: gives on another's stack (a kernel that has
    # the fault) and mm words found held there and waited for with the lock kept (one that has not) together. And at
    # least one give on a thread's own stack in the boot, or the look proved nothing. The count is said as the first
    # gives are made and after each shape, so a boot that dies still has its number.
    row = 'STACK-GIVE'
    why, info = [], []
    if SMPDEBUG_LINE not in text:
        no_reading(row, f'no `{SMPDEBUG_LINE}` line: not a test kernel')
    else:
        KEYS = ('own', 'stray', 'switched-in', 'exposed', 'takes', 'busy', 'cycles', 'longest')
        COUNT = re.compile(r'^testwords: stackgive ' + ' '.join(rf'{k} 0x([0-9a-f]+)' for k in KEYS) + '$', re.M)
        stray = own = 0
        parts = re.split(r'^STACK-GIVE shape (\w+) begins$', text, flags=re.M)
        seen = dict(zip(parts[1::2], parts[2::2]))
        for shape in SG_SHAPES:
            body = seen.get(shape)
            if body is None:
                why.append(f'{shape}: never began')
                continue
            m, d = COUNT.search(body), re.search(rf'^STACK-GIVE shape {shape} rounds (\d+) done (\d+)$', body, re.M)
            said = [int(x) for x in re.findall(r"^testwords: stackgive: give (\d+) of the kernel lock on another thread's stack", body, re.M)]
            if not m or not d:
                n = max(said, default=0)
                stray += n
                why.append(f"{shape}: cut short{f', at least {n} gives on another thread' + chr(39) + 's stack' if n else ''}")
                continue
            c = dict(zip(KEYS, (int(x, 16) for x in m.groups())))
            stray, own, forced = stray + c['stray'], own + c['own'], c['stray'] + c['busy']
            info.append(f"{shape}: {c['stray']} gives on another thread's stack; {forced} forced cases ({c['exposed']} exposed at the "
                        f"switch), {c['busy']} waited with the lock kept, {c['cycles']} cycles, the longest {c['longest']}; "
                        f"{d[2]} of {d[1]} rounds did their work")
            if c['stray']:
                why.append(f"{shape}: {c['stray']} gives on another thread's stack, 0 wanted")
            if forced < SG_FORCED:
                why.append(f'{shape}: NOT-FORCED: {forced} forced cases, at least {SG_FORCED} wanted')
            if int(d[1]) != SG_ROUNDS or d[1] != d[2]:
                why.append(f'{shape}: {d[2]} of {d[1]} rounds did their work, {SG_ROUNDS} wanted')
        pan = bad_lines()
        if pan:
            guard = [x for x in pan if SG_GUARD in x]
            why.insert(0, f'the kernel stopped itself at such a give: {guard[0][:300]}' if guard else f'the kernel said: {pan[0][:300]}')
        elif 'STACK-GIVE done' not in text:
            why.append('no `STACK-GIVE done` line')
        if not own and not stray and len(seen) == len(SG_SHAPES):
            why.append("no give for a wait on a thread's own stack: the look proved nothing")
        if stray:
            why.insert(0, f"{stray} gives of the kernel lock on another thread's stack, 0 wanted")
        info.append(f"{own} gives on the running thread's own stack")
        if why:
            fail(row, '; '.join(why[:8]), why[8:] + info)
        else:
            ok(row, '; '.join(info))
elif a.kind == 'exitnotice':
    # pax#1112: a process's end is told to its parent by SIGCHLD, and wait4(WNOHANG) made on that signal must answer the
    # child, as on Linux. Where a thread of the child still stood on another processor, the kernel sent the signal and
    # answered 0, "nothing has ended", and sent no second signal. A round is forced when the test kernel's own line says it
    # held a thread of that round's child (`pax.slowleave`); at least NT_FORCED rounds must be. The control's child has one
    # thread. Every round, forced or not, wants the child and its status at the first question, and one signal. A round
    # whose parent's wait ran out (`told no`) and whose question was answered 0, the signal counted later, asked before the
    # child had ended and is not read: neither right nor the fault. Too few rounds left by that is no reading of the row,
    # unless a round that was read is wrong. `told no` answered with the child is red: the child was there to collect and
    # nothing had said so, whether or not the question itself then had the signal sent. So is `told no` with no signal at all.
    row = 'WAIT-NOTICE'
    why, info = [], []
    word = re.search(r'^testwords: pax\.slowleave=(\d+) \(a test kernel\)', text, re.M)
    if not word:
        no_reading(row, 'no `testwords: pax.slowleave=MS (a test kernel)` line: not a test kernel given the word')
    else:
        held = set(re.findall(r'^testwords: a slow leave, cpu \d+, slot \d+, tgid (\d+)$', text, re.M))
        got = {k: [x for x in lines('WAIT-NOTICE') if re.match(rf'{k} \d+ ', x)] for k in NT_ROUNDS}
        for k, n in NT_ROUNDS.items():
            if len(got[k]) != n:
                why.append(f'{len(got[k])} of {n} `{k}` rounds')
        if 'WAIT-NOTICE done' not in text:
            why.append('no `WAIT-NOTICE done`')
        aside = [x for k in NT_ROUNDS for x in got[k] if kv(x, 'told') == 'no' and kv(x, 'answer') == 0 and kv(x, 'signals')]
        two, one = ([x for x in got[k] if x not in aside] for k in ('two', 'one'))
        forced = [x for x in two if str(kv(x, 'child')) in held]
        for name, xs in (('forced', forced), ('two-thread rounds not forced', [x for x in two if x not in forced]),
                         ('control', one)):
            early = [x for x in xs if kv(x, 'told') == 'yes' and kv(x, 'answer') == 0]
            if early:
                late = [kv(x, 'late-ms') for x in early]
                why.append(f'{len(early)} of {len(xs)} {name}: SIGCHLD came and wait4 answered 0; the child was there '
                           f'{min(late)} to {max(late)} ms later, with no second signal in {len([1 for x in early if kv(x, "signals") == 1])}')
            silent = [x for x in xs if kv(x, 'told') == 'no' and kv(x, 'answer') == kv(x, 'child')]
            if silent:
                why.append(f'{len(silent)} of {len(xs)} {name}: no SIGCHLD came though the child could be collected; the parent asked '
                           f'when its wait ran out: {silent[0]}')
            for x in xs:
                if x in early or x in silent:
                    continue
                if kv(x, 'told') != 'yes' or kv(x, 'answer') != kv(x, 'child') or kv(x, 'status') != '0x500' or kv(x, 'signals') != 1:
                    why.append(f'{name}: {x}')
        pan = bad_lines()
        if pan:
            why.append(f'the kernel said: {pan[0][:300]}')
        short = len(forced) < NT_FORCED
        thin = bool(aside) and not why and (short or len(one) < NT_ROUNDS['one'])
        if short:
            why.append(f'NOT-FORCED: {len(forced)} rounds had a thread of the child held, at least {NT_FORCED} wanted')
        info.append(f'{len(forced)} of {len(two)} rounds forced (a thread of the child held {word[1]} ms on its processor), '
                    f'{len(one)} control rounds, each answered at its SIGCHLD with the child and its status')
        if aside:
            info.append(f'{len(aside)} rounds not read: the parent stopped waiting before the child had ended: {aside[0]}')
        if thin:
            no_reading(row, f'{len(forced)} forced and {len(one)} control rounds could be read, {NT_FORCED} and {NT_ROUNDS["one"]} wanted; {info[-1]}')
        elif why:
            fail(row, '; '.join(why[:6]), why[6:])
        else:
            ok(row, '; '.join(info))
    # Everyone else an end is told to (notice-probe.h's `EXIT-TOLD` lines). Who is told by SIGCHLD asks once a signal: that
    # question must answer the child (`heir` hears of its own child's end too, so it may ask twice). `block` is a tracer
    # asleep in wait4: it must come back. In `proc` and `block` the parent is told after the tracer, and asks once.
    held = set(re.findall(r'^testwords: a slow leave, cpu \d+, slot \d+, tgid (\d+)$', text, re.M))
    for name, row in NX_ROWS.items():
        why = []
        if not word:
            no_reading(row, 'no `testwords: pax.slowleave=MS (a test kernel)` line: not a test kernel given the word')
            continue
        got = {k: [x for x in lines('EXIT-TOLD') if re.match(rf'{name} {k} \d+ ', x)] for k in NX_ROUNDS}
        for k, n in NX_ROUNDS.items():
            if len(got[k]) != n:
                why.append(f'{len(got[k])} of {n} `{k}` rounds')
        # the kernel's line names the child, not the thread it held: `cpu` says where the wanted one was seen, -1 for nowhere
        forced = [x for x in got['two'] if str(kv(x, 'child')) in held and kv(x, 'cpu') > 0]
        for kind, xs in (('forced', forced), ('two-thread rounds not forced', [x for x in got['two'] if x not in forced]), ('control', got['one'])):
            bad = {}
            for x in xs:
                if kv(x, 'setup') != 0:
                    w = f'the tracer could not seize ({kv(x, "setup")})'
                elif name == 'block' and kv(x, 'answer') == 0:
                    w = 'the tracer asleep in wait4 was never woken for the end'
                elif name != 'block' and kv(x, 'signals') == 0:
                    w = 'no SIGCHLD came'
                elif kv(x, 'answer') == 0:
                    w = 'every question asked on a signal was answered 0'
                elif kv(x, 'answer') != kv(x, 'asked-for') or kv(x, 'status') != '0x500' or kv(x, 'collected') != 'yes':
                    w = 'a wrong answer'
                elif name in ('waitid', 'proc', 'thread') and (kv(x, 'signals') != 1 or kv(x, 'asks') != 1):
                    w = 'more than one signal for one end'
                elif name in ('proc', 'block') and (kv(x, 'parent-answer') != kv(x, 'child') or kv(x, 'parent-status') != '0x500' or
                                                    kv(x, 'parent-asks') != 1):
                    w = 'the parent was not told, or not answered, after the tracer had collected'
                else:
                    continue
                bad.setdefault(w, []).append(x)
            why += [f'{len(v)} of {len(xs)} {kind}: {w}, such as `{v[0]}`' for w, v in bad.items()]
        if len(forced) < NT_FORCED:
            why.append(f'NOT-FORCED: {len(forced)} rounds had a thread of the child held, at least {NT_FORCED} wanted')
        if 'EXIT-TOLD done' not in text:
            why.append('no `EXIT-TOLD done`')
        pan = bad_lines()
        if pan:
            why.append(f'the kernel said: {pan[0][:300]}')
        say(row, why, [f'{len(forced)} of {len(got["two"])} rounds forced, {len(got["one"])} control rounds: each told, and each answered the child and its status'])
    # The parent told while it runs (notice-probe.h's `EXIT-PROMPT` lines): its handler within 3 s of the child's exit_group,
    # one signal, and the child answered by the one question asked then. Where the kernel counts the returns whose look was
    # skipped, a forced round must also have had some, or it says nothing about a remembered "nothing to take".
    row, why, info = 'NOTICE-PROMPT', [], []
    if not word:
        no_reading(row, 'no `testwords: pax.slowleave=MS (a test kernel)` line: not a test kernel given the word')
    else:
        for shape, least in NP_SKIPPED.items():
            xs = [x for x in lines('EXIT-PROMPT') if re.match(rf'{shape} \d+ ', x)]
            if len(xs) != NP_ROUNDS:
                why.append(f'{len(xs)} of {NP_ROUNDS} `{shape}` rounds')
            bad = {}
            for x in xs:
                if kv(x, 'told') != 'yes':
                    w = 'the running parent never took a SIGCHLD' if kv(x, 'signals') == 0 else 'the running parent took it late'
                elif kv(x, 'answer') == 0:
                    w = 'SIGCHLD came and wait4 answered 0'
                elif kv(x, 'answer') != kv(x, 'child') or kv(x, 'status') != '0x500':
                    w = 'a wrong answer'
                elif kv(x, 'signals') != 1:
                    w = 'more than one signal for one end'
                else:
                    continue
                bad.setdefault(w, []).append(x)
            why += [f'{len(v)} of {len(xs)} {shape}: {w}, such as `{v[0]}`' for w, v in bad.items()]
            on = [x for x in xs if str(kv(x, 'child')) in held]
            seen = [kv(x, 'skipped') for x in on if isinstance(kv(x, 'skipped'), int)]
            counted = any(n >= 0 for n in seen)
            forced = [n for n in seen if not counted or n >= least]
            if len(forced) < NP_FORCED:
                why.append(f'{shape}: NOT-FORCED: {len(on)} rounds had a thread of the child held, {len(forced)} of them '
                           + (f'with at least {least} looks skipped, ' if counted else '') + f'at least {NP_FORCED} wanted')
            info.append(f'{shape}: {len(forced)} of {len(xs)} rounds forced, '
                        + (f'{min(forced, default=0)} looks skipped at least' if counted else 'this kernel skips no look'))
        if 'EXIT-PROMPT done' not in text:
            why.append('no `EXIT-PROMPT done`')
        pan = bad_lines()
        if pan:
            why.append(f'the kernel said: {pan[0][:300]}')
        say(row, why, info)
elif a.kind == 'zerocheck':
    # The zeroing check. The test kernel given `pax.zerocheck` fills each page it is about to zero for a process with
    # 0x5a bytes first and counts each zeroing by its site; it reads each new page table just after its zeroing (a
    # dirty one counted, then zeroed). The probe (zero-probe.h) reads its own bss (worker 0, the kernel's load), then a
    # worker a processor, each an exec'd image, reads its bss and every page it is handed in five steps at its first
    # read. A step row (ZERO-BSS, -STACK, -MMAP, -BRK, -REUSE, -DONTNEED): every worker's line for the step, none
    # failed, no byte not 0, at least ZERO_STEPS' least pages read (the bss step: every worker and the probe itself),
    # and each of its sites' fills at least ZERO_SITES' least in the kernel's last count line. ZERO-TABLES: no dirty
    # table, at least ZERO_TABLES_EACH a worker and ZERO_TABLES_FLOOR more read, and the table site's fills as many.
    # Every row also needs the probe's start line and end and no panic. A boot without the word's line is not a
    # reading.
    if ZERO_WORD not in text:
        for row in [v[0] for v in ZERO_STEPS.values()] + ['ZERO-TABLES']:
            no_reading(row, f'no `{ZERO_WORD}` line: not a test kernel given pax.zerocheck')
    else:
        common = []
        st = re.search(r'^SMP-ZERO start pid \d+ workers (\d+)$', text, re.M)
        workers = int(st[1]) if st else 0
        if not st:
            common.append('no `SMP-ZERO start` line')
        if 'SMP-ZERO done' not in text:
            common.append('no `SMP-ZERO done` line')
        pan = bad_lines()
        if pan:
            common.append(f'the kernel said: {pan[0][:300]}')
        for m in re.finditer(r'^SMP-ZERO worker (\d+) pid (-?\d+) status (0x[0-9a-f]+) wait (-?\d+)$', text, re.M):
            common.append(f'worker {m[1]} ended with status {m[3]} (wait {m[4]})')
        reports = re.findall(r'^testwords: zerocheck((?: (?:vm|madvise|exec|load|stack|table) \d+){6})$', text, re.M)
        tables = re.findall(r'^testwords: zerocheck tables (\d+) dirty (\d+) first-entry (\d+|none)$', text, re.M)
        fills = {m[1]: int(m[2]) for m in re.finditer(r' (\S+) (\d+)', reports[-1])} if reports else {}

        def unseen(sites):
            out = []
            for site in sites:
                each, floor = ZERO_SITES[site]
                least = each * workers + floor
                if site not in fills:
                    out.append('no `testwords: zerocheck` count line' if not reports else f'no {site} count')
                elif fills[site] < least:
                    out.append(f'{fills[site]} pages filled at the {site} site, at least {least} wanted')
            return out

        def filled(sites):
            return ', '.join(f'{fills.get(s, "no")} filled at {s}' for s in sites)
        steps = {}
        for m in re.finditer(r'^SMP-ZERO step (\S+) worker (\d+) (?:pages (\d+) bad (\d+)(?: first (0x[0-9a-f]+) value '
                             r'(0x[0-9a-f]+))?|failed (.*))$', text, re.M):
            steps.setdefault(m[1], {})[int(m[2])] = (int(m[3]) if m[3] else None, int(m[4]) if m[4] else 0, m[5], m[6], m[7])
        for step, (row, least, sites) in ZERO_STEPS.items():
            why = list(common)
            seen = steps.get(step, {})
            want = set(range(0 if step == 'bss' else 1, workers + 1))
            if want - set(seen):
                why.append(f'no line from worker {min(want - set(seen))} ({len(want - set(seen))} of {len(want)} missing)')
            pages = bad = 0
            for w in sorted(seen):
                n, b, at, val, failed = seen[w]
                if failed is not None:
                    why.append(f'worker {w} failed: {failed}')
                    continue
                pages += n
                bad += b
                if b:
                    why.append(f'worker {w}: {b} words not 0 in {n} pages, the first {at} {val}')
                if n < least:
                    why.append(f'worker {w}: {n} pages read, at least {least} wanted')
            why += unseen(sites)
            say(row, why, [f'{step}: {pages} pages read by {len(seen)} workers, {bad} words not 0; {filled(sites)}'])
        why = list(common)
        if not tables:
            why.append('no `testwords: zerocheck tables` line')
        else:
            n, dirty, first = int(tables[-1][0]), int(tables[-1][1]), tables[-1][2]
            if dirty:
                why.append(f'{dirty} of {n} new page tables not zero after their zeroing, the first at entry {first}')
            if n < ZERO_TABLES_EACH * workers + ZERO_TABLES_FLOOR:
                why.append(f'{n} page tables read, at least {ZERO_TABLES_EACH * workers + ZERO_TABLES_FLOOR} wanted')
        why += unseen(('table',))
        say('ZERO-TABLES', why, [(f'{tables[-1][0]} new page tables read, {tables[-1][1]} dirty' if tables else 'no count') +
                                 f'; {filled(("table",))}'])
elif a.kind in ('tscwait', 'tscfallback'):
    # A relative wait's tick from the TSC. kernel/timer's `after_ns` puts a relative deadline inside the current tick
    # from the TSC when it may, else from the clock (pax#852's reckoning). The test kernel given `pax.tscafter` reckons
    # every call both ways, the clock's first, and counts: calls, those the TSC answered (fast), answers before the
    # clock's (early), after it (late), and the most ticks after. The probe's four workers make 500 relative waits each
    # at every phase of the tick (tsc-probe.h). TSC-AFTER (`pax.tscinvariant`: the TSC taken as invariant): at least
    # the probe's calls, no early answer, none more than one tick late, at most TSC_LATE_PER_MILLE in a thousand late,
    # at least half answered by the TSC. TSC-AFTER-FALLBACK (`pax.tscfallback`): every answer the clock's (no fast,
    # early or late). Both: every worker's waits ended by their timeouts, none refused, CLOCK_MONOTONIC never short
    # of a timeout. A boot without the word's line is not a reading.
    row = 'TSC-AFTER' if a.kind == 'tscwait' else 'TSC-AFTER-FALLBACK'
    why, info = [], []
    if TSC_WORD not in text:
        no_reading(row, f'no `{TSC_WORD}` line: not a test kernel given pax.tscafter')
    else:
        reps = [tuple(int(x) for x in m.groups()) for m in re.finditer(
            r'^testwords: tscafter calls (\d+) fast (\d+) early (\d+) late (\d+) latemax (\d+)$', text, re.M)]
        st = re.search(r'^SMP-TSC start invariant (\d) tsc-hz (\d+)$', text, re.M)
        workers = re.findall(r'^SMP-TSC worker (\d+) waits (\d+) mono-early (\d+) refused (\d+) late-max-us (\d+)$',
                             text, re.M)
        done = re.search(r'^SMP-TSC done workers (\d+) bad (\d+)$', text, re.M)
        pan = bad_lines()
        if pan:
            why.append(f'the kernel said: {pan[0][:300]}')
        if len(reps) < 2:
            why.append(f'{len(reps)} `testwords: tscafter` count lines, 2 wanted (before and after the waits)')
        else:
            (c0, f0, _e0, _l0, _m0), (c1, f1, e1, l1, m1) = reps[0], reps[-1]
            calls, fast = c1 - c0, f1 - f0
            info.append(f'{calls} relative waits reckoned both ways, {fast} answered by the TSC; {e1} answers before the '
                        f'clock\'s, {l1} after it, at most {m1} tick(s) after')
            if calls < TSC_WORKERS * TSC_WAITS:
                why.append(f'{calls} calls compared, at least {TSC_WORKERS * TSC_WAITS} wanted')
            if e1:
                why.append(f'{e1} answers before the clock\'s (a wait ended early)')
            if a.kind == 'tscwait':
                if m1 > 1:
                    why.append(f'an answer {m1} ticks after the clock\'s, one at most')
                if l1 * 1000 > TSC_LATE_PER_MILLE * max(c1, 1):
                    why.append(f'{l1} of {c1} answers after the clock\'s, at most {TSC_LATE_PER_MILLE} in a thousand')
                if fast * 2 < max(calls, 1):
                    why.append(f'{fast} of {calls} calls answered by the TSC, at least half wanted (the fast path not taken)')
            elif fast or l1 or m1:
                why.append(f'{fast} answered by the TSC, {l1} late: every answer the clock\'s wanted')
        if st:
            info.append(f'CPUID says the TSC is {"" if st[1] == "1" else "not "}invariant; the probe\'s TSC {st[2]} Hz')
        else:
            why.append('no `SMP-TSC start` line')
        if len(workers) != TSC_WORKERS:
            why.append(f'{len(workers)} worker lines, {TSC_WORKERS} wanted')
        for w, n, early, refused, late in workers:
            if int(n) != TSC_WAITS or int(early) or int(refused):
                why.append(f'worker {w}: {n} waits, {early} short by CLOCK_MONOTONIC, {refused} refused')
        if workers:
            info.append('the most a wait ran past its timeout, by the probe\'s TSC: ' +
                        ', '.join(f'{x[4]} us' for x in workers) + ' (printed)')
        if not done or done[2] != '0':
            why.append('no `SMP-TSC done` line with every worker ended 0')
        say(row, why, info)
elif a.kind == 'pat':
    # Each application processor holds its IA32_PAT to the boot processor's before it runs a thread. The test kernel
    # given `pax.patwrong` gives processor 1 the power-on value first, so the path that sets one runs in every take,
    # whatever the bootloader left. A boot without the word's line is not a reading.
    if PAT_WORD not in text:
        no_reading('SMP-PAT', f'no `{PAT_WORD}` line: not a test kernel given pax.patwrong')
    else:
        why = [f'the kernel said: {x[:300]}' for x in bad_lines(ending=True)[:1]]
        came = re.findall(r"^cpus: cpu (\d+) came with pat (0x[0-9a-f]{16}), set to the boot processor's$", text, re.M)
        same = re.findall(rf'^cpus: cache attributes the same on {N} processors \((\d+) set\), pat (0x[0-9a-f]{{16}})$',
                          text, re.M)
        if came.count(('1', PAT_POWER_ON)) != 1:
            why.append(f'cpu 1 not named once as set from {PAT_POWER_ON}: {came}')
        if len(same) != 1:
            why.append(f'{len(same)} lines saying {N} processors the same, 1 wanted')
        elif int(same[0][0]) != len(came):
            why.append(f'{same[0][0]} said set, {len(came)} named')
        elif same[0][1] == PAT_POWER_ON:
            why.append(f'the processors agree on the power-on value {PAT_POWER_ON}')
        say('SMP-PAT', why, [f'{len(came)} processor(s) named and set' + ('' if why else f', {N} the same after')])
elif a.kind == 'futexoff':
    say('SMP-ACTIVE', active_facts(p0, N, N, True), [])
    fx = runpy.run_path(str(pathlib.Path(__file__).with_name('futexoff-runtime.py')))
    evidence = fx['evaluate'](text, N)
    for row, why in evidence.items():
        if a.halted == 0 or bad_lines():
            why.append('timeout or unexpected kernel diagnostic')
        say(row, why, ['forced mmap vs wait/wake; reservation, value check and late retake'])
    futex_rows()
elif a.kind == 'exitoff':
    # pax#734: a thread's exit inside a sibling's bounded hold of the space's mm word (tests/mpx6-smp.d/exitoff-runtime.py);
    # MEM-EXIT-RACE: that exit against its group's end, an exec and an unmap of its word's page
    say('SMP-ACTIVE', active_facts(p0, N, N, True), [])
    xo = runpy.run_path(str(pathlib.Path(__file__).with_name('exitoff-runtime.py')))
    evidence = xo['evaluate'](text, N, tsc_hz(), TIMED)
    if a.halted == 0:
        evidence['MM-EXIT-OFFLOCK'].append('guest boot exceeded its bound')
    bad = bad_lines()
    for row, why in evidence.items():
        if why is None:
            not_asked([row], 'under four processors: no exit inside a sibling\'s hold')
        else:
            say(row, why + ([f'the kernel said: {bad[:3]}'] if bad else []),
                [xo['race_info'](text, tsc_hz()) if row == 'MEM-EXIT-RACE' else xo['info'](text, tsc_hz(), UNTIMED)])
elif a.kind == 'execspace':
    say('SMP-ACTIVE', active_facts(p0, N, N, True), [])
    evidence = runpy.run_path(str(pathlib.Path(__file__).with_name('exec-runtime.py')))['evaluate'](text, N)
    if a.halted == 0:
        evidence['MEM-EXEC-SPACE'].append('guest boot exceeded its bound')
    for row, why in evidence.items():
        if why is None:
            not_asked([row], 'one processor: no concurrent builder or island-death claim')
        else:
            say(row, why, ['raw exec snapshots, file-selected immutable signatures and exact private page lifetimes'])
elif a.kind == 'pickdeaf':
    # pax#767: one private anonymous mmap whose placement search must answer a shootdown from another processor while it
    # walks. The test kernel's `pax.pickshoot=MS` asks one MS ms into the call; the answer must come within one page's
    # work (a cycle count, 1e7 under KVM, 2e8 under TCG) and the call end -ENOMEM (the guest's memory cannot back the
    # size). Before the fix the walk answers nothing: the requester's bound passes and the kernel panics. The kind runs
    # alone in its boot, the panic or the probe's end ends it (`halt`, or `PANIC`), the boot's bound behind it.
    row, other = ('MEM-PICK-ANSWER', 'MEM-PICK-ANSWER-TCG') if KVM else ('MEM-PICK-ANSWER-TCG', 'MEM-PICK-ANSWER')
    cap = 10_000_000 if KVM else 200_000_000
    why, info = [], []
    begin = re.search(r'^SMP-PICKDEAF begin size (\d+)$', text, re.M)
    word = re.search(r'^testwords: pax\.pickshoot=(\d+) \(a test kernel\)', text, re.M)
    shot = re.findall(r'^testwords: pickshoot: cpu (\d+) sys:9 off the lock, mm held, seen (\d+) ms; answered after (\d+) cycles$', text, re.M)
    call = re.search(r'^SMP-PICKDEAF size (\d+) mmap-us (\d+) ret (-?\d+)$', text, re.M)
    panics = bad_lines(ending=True)
    if not word:
        why.append('no `testwords: pax.pickshoot=MS (a test kernel)` line: the word did not act (unforced)')
    if panics:
        why.append(f'the kernel said: {panics[0][:300]}')
    if not shot:
        why.append('no `testwords: pickshoot:` line: the shootdown was not answered')
    elif len(shot) > 1:
        why.append(f'{len(shot)} pickshoot lines, want one')
    else:
        c = int(shot[0][2])
        info.append(f'cpu {shot[0][0]} answered after {c} cycles (at most {cap}), seen {shot[0][1]} ms into the call')
        if c > cap:
            why.append(f'the shootdown waited {c} cycles, more than {cap}: the walk answered late')
    if not call:
        why.append('no `SMP-PICKDEAF` line: the call did not come back')
    else:
        info.append(f'size {call[1]} bytes, mmap-us {call[2]}, ret {call[3]}')
        if int(call[3]) != -12:
            why.append(f'ret {call[3]}, want -12 (ENOMEM: the guest cannot back {call[1]} bytes)')
    if a.halted == 0:
        why.append('guest boot exceeded its bound')
    # pax#830: since the search is fast the shot lands in the map loop, whose first touch of each guest frame the host
    # serves under KVM; without preallocated guest RAM the cycle count times the host (hasu P2c/P2d: 2 of 6 late without
    # it, 0 of 6 with it). qemu-run's meta `cmd:` line must carry `-mem-prealloc`; TCG is not judged by this.
    if KVM:
        mp = pathlib.Path(f'{a.serial}.meta')
        cmd = re.search(r'^cmd: (.*)$', mp.read_text(errors='replace'), re.M) if mp.exists() else None
        if not cmd or ' -mem-prealloc' not in f' {cmd[1]} ':
            why.append('guest RAM not preallocated (no `-mem-prealloc` on the meta\'s cmd line): the answer would time the host\'s first touch')
    # the guard: the word fires on the first mmap of the target that holds its mm word off the lock for MS ms, which an
    # earlier call can do (its search over, the map loop answering at every page in milliseconds). The line is the call's
    # only when it falls between the probe's start line and the call's own line; a boot where it does not is no reading.
    spans = [m.start() for m in re.finditer(r'^testwords: pickshoot: cpu \d+ sys:9 off the lock', text, re.M)]
    stray = None
    if len(spans) == 1 and not panics:
        if not begin:
            stray = 'no `SMP-PICKDEAF begin` line: the shot cannot be placed in the call'
        elif spans[0] < begin.start():
            stray = 'the shootdown line came before the probe\'s start line: the word fired in an earlier mmap'
        elif call and spans[0] > call.start():
            stray = 'the shootdown line came after the call\'s own line: the word fired outside the call'
    if stray:
        no_reading(row, f'{stray}; a misfire is no reading, rerun the boot ({"; ".join(info)})')
    else:
        say(row, why, info)
    not_asked([other], f'{"KVM" if not KVM else "TCG"} judges the other form of this row; this boot is {accel() or "no accelerator said"}')
elif a.kind in ('placework', 'pickwork'):
    # pax#767, part 2: the placement search's work in loop turns, never in time (the test kernel's `pax.pickwork` counter says
    # each call's turns; cycles are printed beside them and never gated). One PROT_NONE private range per rung takes no frame:
    # the call is the search. placework: MAP_FIXED_NOREPLACE then plain MAP_FIXED over a free range below the cursor, two
    # `place` lines a rung, each at most 4,096 turns. pickwork: the kernel picks the address; one candidate and at most
    # 4,096 turns a rung, with the top rung at most twice the first. Read only within the probe's begin/end window.
    fixed = a.kind == 'placework'
    name = 'PLACE' if fixed else 'PICK'
    row, other = (f'MEM-{name}-WORK', f'MEM-{name}-WORK-TCG') if KVM else (f'MEM-{name}-WORK-TCG', f'MEM-{name}-WORK')
    rungs = [4096, 1 << 20, 1 << 30, 64 << 30] if KVM else [4096, 1 << 20, 64 << 20, 1 << 30]
    cap = 4096
    kind = 'place' if fixed else 'pick'
    b = re.search(rf'^SMP-{name}WORK begin$', text, re.M)
    e = re.search(rf'^SMP-{name}WORK end$', text, re.M)
    panics = bad_lines(ending=True)
    why, info = [], []
    if not (b and e and b.start() < e.start()):
        no_reading(row, f'no SMP-{name}WORK begin ... end window in the boot')
    else:
        win = text[b.end():e.start()]
        lines = re.findall(r'^testwords: pickwork kind (\w+) n (\d+) ret (-?\d+) candidates (\d+) turns (\d+) cycles (\d+)$', win, re.M)
        calls = re.findall(rf'^SMP-{name}WORK size (\d+) (.*)$', win, re.M)
        if panics:
            why.append(f'the kernel said: {panics[0][:300]}')
        if not lines:
            no_reading(row, 'no `testwords: pickwork` line in the probe\'s window: the counter did not act (pax.pickwork)')
        else:
            if [int(r) for r, _ in calls] != rungs:
                why.append(f'{len(calls)} probe result lines, want {len(rungs)} in rung order {rungs}')
            turns = {}
            picked = {}
            for r in rungs:
                mine = [x for x in lines if x[0] == kind and int(x[1]) == r]
                want = 2 if fixed else 1
                if len(mine) != want:
                    why.append(f'size {r}: {len(mine)} `{kind}` lines, want {want}')
                for x in mine:
                    t = int(x[4])
                    info.append(f'size {r} ret {x[2]} candidates {x[3]} turns {t} cycles {x[5]}')
                    if t > cap:
                        why.append(f'size {r}: {t} turns, more than {cap}')
                    if not fixed and (int(x[3]) != 1 or t == 0):
                        why.append(f'size {r}: {x[3]} candidates and {t} turns, want one candidate and positive work')
                    if fixed and int(x[2]) <= 0:
                        why.append(f'size {r}: ret {x[2]}, want the range')
                    turns[r], picked[r] = t, int(x[2])
            for c in calls:
                if fixed:
                    rets = re.findall(r'noreplace (-?\d+) fixed (-?\d+)', c[1])
                    at = re.search(r'\bat (\d+) ', c[1])
                    if not rets or not at or int(rets[0][0]) != int(at[1]) or int(rets[0][1]) != int(at[1]):
                        why.append(f'size {c[0]}: the probe\'s calls did not both return the range: {c[1]}')
                else:
                    ret = re.fullmatch(r'ret (-?\d+)', c[1])
                    if not ret or int(ret[1]) <= 0:
                        why.append(f'size {c[0]}: the map failed or had no result: {c[1]}')
                    elif int(ret[1]) != picked.get(int(c[0])):
                        why.append(f'size {c[0]}: the probe and counter returned different addresses')
            if not fixed and rungs[0] in turns and rungs[-1] in turns and turns[rungs[-1]] > 2 * turns[rungs[0]]:
                why.append(f'top rung {turns[rungs[-1]]} turns exceeds twice 4 KiB rung {turns[rungs[0]]}')
            say(row, why, info)
    not_asked([other], f'{"KVM" if not KVM else "TCG"} judges the other form of this row; this boot is {accel() or "no accelerator said"}')
elif a.kind == 'pickclash':
    # Eight real PTEs staggered by size/2 + PAGE below the cursor. Read one pick, independently
    # calculate the highest clean interval from that geometry, and bound the work across nine runs.
    row = 'MEM-PICK-CLASH'
    size = 1 << (30 if KVM else 26)
    b = re.search(r'^SMP-PICKCLASH begin size (\d+) cursor (-?\d+) installed (\d+)$', text, re.M)
    e = re.search(r'^SMP-PICKCLASH end ret (-?\d+)$', text, re.M)
    if not (b and e and b.end() < e.start()):
        no_reading(row, 'no SMP-PICKCLASH begin ... end window in the boot')
    else:
        why, info = [], []
        calls = re.findall(r'^testwords: pickwork kind pick n (\d+) ret (-?\d+) candidates (\d+) turns (\d+) cycles (\d+)$',
                           text[b.end():e.start()], re.M)
        if not calls:
            no_reading(row, 'no pick counter in the clash window')
        else:
            n, cursor, installed = map(int, b.groups())
            expected = cursor - 8 * (size // 2 + 4096) - size
            if panics := bad_lines(ending=True):
                why.append(f'the kernel said: {panics[0][:300]}')
            if n != size or installed != 8 or cursor % 4096 or expected < 65536:
                why.append(f'not the eight-obstacle fixture: size {n} cursor {cursor} installed {installed}, want size {size}')
            if len(calls) != 1:
                why.append(f'{len(calls)} pick readings, want one')
            for length, ret, candidates, turns, cycles in [tuple(map(int, c)) for c in calls]:
                info.append(f'size {n} cursor {cursor} installed {installed} ret {ret} expected {expected} '
                            f'candidates {candidates} turns {turns} cycles {cycles}')
                if length != n or ret != int(e[1]) or ret != expected:
                    why.append(f'counter {length}/{ret}, probe {n}/{e[1]}, want {size}/{expected}')
                if candidates != 9 or not 0 < turns <= 9 * 4096:
                    why.append(f'{candidates} candidates, {turns} turns, want nine candidates and 1..36864 turns')
            say(row, why, info)
elif a.kind == 'picksame':
    # pax#767, part 2: the placement's layout guard. The test kernel (`pax.picksame`) answers each `place` twice over: the old
    # page walks first, as a pure oracle, then the walk it bounds, and compares them (and checks the oracle's own
    # preconditions: page-aligned reservation and record bounds, and that the leaf walk finds a mapped page in a fixed range
    # exactly when the page walk does). Seeds 1, 2 and 3 of the probe's fixed mix: at least 1,000 calls compared a seed (the
    # running line every 64 calls: its reading is read within 63 of the seed's marks), and no mismatch anywhere in the boot.
    row, other = ('MEM-PICK-SAME', 'MEM-PICK-SAME-TCG') if KVM else ('MEM-PICK-SAME-TCG', 'MEM-PICK-SAME')
    why, info = [], []
    panics = bad_lines(ending=True)
    counts = [(m.start(), int(m[1]), int(m[2])) for m in re.finditer(r'^testwords: picksame calls (\d+) mismatches (\d+)$', text, re.M)]
    miss = list(re.finditer(r'^testwords: picksame MISMATCH .*$', text, re.M))

    def upto(pos):
        before = [c for c in counts if c[0] < pos]
        return before[-1][1] if before else 0
    seeds = {}
    for m in re.finditer(r'^SMP-PICKFUZZ seed (\d+) (begin|end)', text, re.M):
        seeds.setdefault(int(m[1]), {})[m[2]] = m.start()
    if not seeds or not any('end' in v for v in seeds.values()):
        no_reading(row, 'no `SMP-PICKFUZZ seed` begin and end lines in the boot')
    elif not counts:
        no_reading(row, 'no `testwords: picksame calls` line: the oracle did not act (pax.picksame)')
    else:
        if panics:
            why.append(f'the kernel said: {panics[0][:300]}')
        for sd in (1, 2, 3):
            v = seeds.get(sd, {})
            if 'begin' not in v or 'end' not in v:
                why.append(f'seed {sd}: no begin and end lines')
                continue
            c = upto(v['end']) - upto(v['begin'])
            nmiss = sum(v['begin'] < m.start() < v['end'] for m in miss)
            info.append(f'seed {sd}: {c} calls compared, {nmiss} mismatches')
            if c < 1000:
                why.append(f'seed {sd}: {c} calls compared, want at least 1000')
            fixture = re.findall(rf'^SMP-PICKFUZZ seed {sd} lazy at (-?\d+) installed (-?\d+) picked (-?\d+)$',
                                  text[v['begin']:v['end']], re.M)
            if len(fixture) != 1:
                why.append(f'seed {sd}: no unique lazy reservation witness')
            else:
                at, installed, picked = map(int, fixture[0])
                if at < 65536 or at % 4096 or installed != at or picked != at - 4096:
                    why.append(f'seed {sd}: lazy slot {at}, installed {installed}, picked {picked}, want its preceding page')
        info.append(f'{counts[-1][1]} calls, {max(counts[-1][2], len(miss))} mismatches in all')
        if miss:
            why.append(f'{len(miss)} mismatches, the first: {miss[0][0][:200]}')
        if counts[-1][2] != 0:
            why.append(f'the running count says {counts[-1][2]} mismatches')
        say(row, why, info)
    not_asked([other], f'{"KVM" if not KVM else "TCG"} judges the other form of this row; this boot is {accel() or "no accelerator said"}')
elif a.kind == 'vforkexec':
    # pax#631: a vfork child's exec beside a sibling of its parent that takes the space's mm word. An exec that took the
    # parent's word (the space it ran in) and gave back its own area's left the parent's held by the exec's processor:
    # the sibling's next take on another processor spun under the kernel lock and every processor stopped. The boot's
    # bound is this row's deadline (--bound, --halted 0 when it passed)
    want = 50
    rounds = [s for s in lines('SMP-MEM vforkexec') if s.startswith('round ')]
    done = re.search(r'^SMP-MEM vforkexec done rounds (\d+) ok (\d+)$', text, re.M)
    why, info = [], []
    if not re.search(r'^SMP-MEM vforkexec begin\b', text, re.M):
        why.append('no `SMP-MEM vforkexec begin`: the rounds never started')
    elif not done:
        last = kv(rounds[-1], 'round') if rounds else None
        nxt = last + 1 if isinstance(last, int) else 0
        ended = f'rounds 0-{last} ended' if isinstance(last, int) else 'no round ended'
        if a.halted == 0:
            why.append(f"the row's deadline of {a.bound if a.bound else '?'} s passed inside round {nxt} of {want}: {ended}, "
                       f"then the boot went quiet (not halted)")
        else:
            why.append(f'no `SMP-MEM vforkexec done` after round {nxt - 1} of {want}')
    else:
        total, good = int(done[1]), int(done[2])
        if total != want:
            why.append(f'{total} rounds, want {want}')
        if good != total:
            why.append(f"{good} of {total} rounds ended with the child's exit 0: "
                       + '; '.join(s for s in rounds if kv(s, 'status') != '0x0')[:300])
        ops = [kv(s, 'churn-ops') for s in rounds]
        info.append(f'{good} of {total} vfork children exec\'d and exited 0; the sibling\'s map and unmap calls in the '
                    f'rounds {sum(o for o in ops if isinstance(o, int))}')
    bad = bad_lines()
    if bad:
        why.append(f'the kernel said: {bad[:3]}')
    say('MEM-VFORK-EXEC', why, info)
elif a.kind == 'testwords':
    # the shipped kernel given both test words: each ignored by name, root's power-off powers off, no PANIC,
    # and no test op or test panic in its ELF
    why = []
    for w in ('pax.nopoweroff', 'pax.panictest'):
        if f'testwords: {w} ignored (not a test kernel)' not in text:
            why.append(f'no `testwords: {w} ignored (not a test kernel)` line')
    if a.qemu_status != 0:
        why.append(f'QEMU ended with status {a.qemu_status} (0: the machine powered off)')
    # px166 (stage 3): the lock's ledger and its /proc/pax-klock live in the test build alone; the shipped kernel has
    # no such file, the probe's open failing with ENOENT. Any content there is the instrument shipped.
    kf = re.search(r'^SMP-KLOCKFILE begin\n(.*?)^SMP-KLOCKFILE end$', text, re.M | re.S)
    if not kf:
        why.append('no /proc/pax-klock read (the probe\'s SMP-KLOCKFILE block)')
    elif not re.fullmatch(r'open failed, errno \d+\n', kf[1]):
        why.append(f'the shipped kernel has /proc/pax-klock: {kf[1].splitlines()[:2]}')
    elif kf[1] != 'open failed, errno 2\n':
        why.append(f'/proc/pax-klock: {kf[1].strip()}, not ENOENT')
    # the test op and test panic by name, and the test op's static `fired`, which survives the release tier's inlining
    test = sorted(n for n in symbols() if n.startswith(('_Wtestwords.fire$', '_Wtestwords.test_panic$', '_Wtestwords.fired.')))
    if test:
        why.append(f'the shipped kernel holds test symbols: {test}')
    bad = bad_lines(ending=True)
    if bad:
        why.append(f'the kernel said: {bad[:3]}')
    if why:
        fail('SMP-TESTWORDS', why[0], why[1:])
    else:
        ok('SMP-TESTWORDS', 'both test words ignored by name, powered off, no test symbol in the shipped ELF, '
                            'no /proc/pax-klock (ENOENT)')
elif a.kind == 'leave':
    # SMP-EXEC-LEAVE: a test kernel given `pax.slowleave=MS` (kernel/testwords) holds each application processor that
    # comes in from ring 3 with its thread ended in place, the lock given back, before it switches that thread off: what
    # a host that has not run that processor does (rows at 4 on two host CPUs: the exec'd leader collected while an
    # ended sibling still ran elsewhere, then `PANIC sched: no process area for slot 0x…06` at that sibling's
    # switch-off). The probe's rounds: four whose main thread exits alone and a sibling then calls exit_group(10), thirty
    # whose sibling execs a program that exits 9, five whose exec'd program is killed by its own SIGKILL; each round's
    # wait4 status, every exec's child line, at least one hold, no PANIC. Then twenty exec-settle rounds, the main
    # thread saying go once a look shows it current on an application processor (`main-cpu`), the exec'ing sibling
    # current beside it: the exec takes the main thread's pid, and a processor still running it shows
    # `current kernel` in /proc/pax-cpus, its CR3 still the space the exec parked. Each is read as SMP-EXIT's are (at
    # the wait4, settled) and 500 ms on, once every hold is long over; the settled reading must be the late one (the
    # rows at 4 on two host CPUs at b06378bb: a settle that looked for the group's thread ids alone read 1392 kB short).
    why = []
    word = re.search(r'^testwords: pax\.slowleave=(\d+) \(a test kernel\)', text, re.M)
    if not word:
        why.append('no `testwords: pax.slowleave=MS (a test kernel)` line: the word was not taken (a shipped kernel?)')
    holds = re.findall(r'^testwords: a slow leave, cpu \d+(?:, slot \d+, tgid (\d+))?$', text, re.M)
    slows = len(holds)
    # a hold of a thread with a tgid: one the exec re-pointed (or an exit_group's), whose switch-off is charged to its
    # leader's area; an exec's old leader has tgid 0 and is charged nothing, so holds of it alone test nothing
    followers = len([t for t in holds if t and t != '0'])
    lv = lines('SMP-LEAVE')
    want = {'leader-exit': (4, '0xa00'), 'exec': (30, '0x900'), 'exec-kill': (5, '0x9'), 'exec-settle': (20, '0x900')}
    got = {k: [x for x in lv if re.match(rf'{k} \d+ ', x)] for k in want}
    done = 'SMP-LEAVE done' in text
    # at 2 the exec-settle rounds go on past twenty until five have opened, sixty at most (the probe's `row_leave`)
    span = {k: ((20, 60) if k == 'exec-settle' and N == 2 else (w, w)) for k, (w, _st) in want.items()}
    if not done or any(not span[k][0] <= len(got[k]) <= span[k][1] for k in want):
        why.append(', '.join(f'{len(got[k])} of {span[k][0]}' + (f' to {span[k][1]}' if span[k][1] != span[k][0] else '')
                             + f' {k}' for k in want) + ' rounds' + ('' if done else ', no `SMP-LEAVE done`'))
    for k, (_w, st) in want.items():
        for r, x in enumerate(got[k]):
            if kv(x, 'status') != st:
                why.append(f'{k} round {r}: status {kv(x, "status")}, want {st}')
    execs = len(got['exec']) + len(got['exec-kill']) + len(got['exec-settle'])
    kids = len([x for x in lines('SMP-EXIT') if x.startswith('exec-child ')])
    if kids != execs:
        why.append(f'{kids} exec-child lines for {execs} execs')
    # the exec-settle rounds: `waited-kb` at the round's wait4, `settled-kb` once no processor runs a thread of the
    # round and a wait4 with no child has run the reap, `late-kb` after 500 ms more and another such reap
    keys = ('waited-kb', 'settled-kb', 'late-kb', 'settle-ms', 'left')
    sr = got['exec-settle']
    unread = [r for r, x in enumerate(sr) if not all(isinstance(kv(x, k), int) for k in keys)]
    if unread:
        why.append(f'exec-settle round {unread[0]}: no MemFree readings (`waited-kb`, `settled-kb`, `late-kb`, '
                   f'`settle-ms`, `left`)' + (f', nor in rounds {unread[1:]}' if len(unread) > 1 else ''))
    read = [(r, x) for r, x in enumerate(sr) if r not in unread]
    # where the main thread ran when it said go: an application processor's index, or -1 when no look in 3 s found it on
    # one beside the exec'ing sibling
    unsaid = [r for r, x in enumerate(sr) if not isinstance(kv(x, 'main-cpu'), int)]
    if unsaid:
        why.append(f'exec-settle round {unsaid[0]}: no `main-cpu` (where the main thread ran at the exec)'
                   + (f', nor in rounds {unsaid[1:]}' if len(unsaid) > 1 else ''))
    forced = len([1 for x in sr if isinstance(kv(x, 'main-cpu'), int) and kv(x, 'main-cpu') > 0])
    on_ap = f'the main thread on an application processor at the exec in {forced} of {len(sr)}'
    # pax#911: where the main thread's looks before go found it, so a round that never placed it says why: at 2 on four
    # host CPUs (each processor really running) the looks found it on CPU 0 in all but 56 of 4207 (8 of 60 rounds placed)
    blind = [r for r, x in enumerate(sr) if not all(isinstance(kv(x, k), int) for k in ('looks', 'main0'))]
    if blind:
        why.append(f'exec-settle round {blind[0]}: no `looks` and `main0` (the main thread\'s looks before go, and those '
                   f'that found it on CPU 0)' + (f', nor in rounds {blind[1:]}' if len(blind) > 1 else ''))
    looked = [x for r, x in enumerate(sr) if r not in blind]
    on0 = (f'its looks found it on CPU 0 in {sum(kv(x, "main0") for x in looked)} of '
           f'{sum(kv(x, "looks") for x in looked)}')
    for r, x in read:
        if kv(x, 'left'):
            why.append(f'exec-settle round {r}: {kv(x, "left")} of its threads still current on a processor '
                       f'{kv(x, "settle-ms")} ms after its wait4')
        elif kv(x, 'settled-kb') < kv(x, 'late-kb') - 64:
            why.append(f'exec-settle round {r}: MemFree settled {kv(x, "settled-kb")} kB, '
                       f'{kv(x, "late-kb") - kv(x, "settled-kb")} kB below the reading 500 ms on ({kv(x, "late-kb")} kB): '
                       f'read while the space the exec left was still parked')
    # the window: a round whose wait4 came back with that space still held. At 2 a round whose main thread was on the
    # application processor at the exec has it there, held, while the wait4 comes back, unless it lost that processor
    # first; five such rounds are wanted, the probe going on past twenty for them (sixty at most), and fewer is
    # NOT-FORCED, a red of its own name: the settle was not put to the test often enough to be judged. At 4 the siblings
    # the exec re-pointed are held beside it and the wait4 waits for them, so the old leader may be gone by then:
    # printed there, not wanted
    opened = len([1 for _r, x in read if kv(x, 'waited-kb') < kv(x, 'late-kb') - 64])
    if word and read and not unread and opened < 5 and N == 2:
        why.append(f'NOT-FORCED: {opened} of {len(read)} exec-settle rounds opened at 2, want 5 (a wait4 back with the '
                   f'space the exec left still held: the window the settle must wait out) ({on_ap}) ({on0})')
    if word and slows == 0:
        why.append('0 slow leaves: no application processor held a thread ended in place (the window never opened)')
    elif word and followers == 0:
        why.append(f'{slows} slow leaves, none of a thread with a tgid: no held thread was one charged at its switch-off '
                   f'(the window held only threads with no process)')
    bad = bad_lines()
    if bad:
        why.append(f'the kernel said: {bad[:3]}')
    if why:
        fail('SMP-EXEC-LEAVE', '; '.join(why[:6]), why[6:])
    else:
        ok('SMP-EXEC-LEAVE', f'4 leader-exit, 30 exec, 5 exec-kill and {len(sr)} exec-settle rounds, each its status; '
                             f'{slows} slow leaves, {followers} of a thread with a tgid (an application processor held '
                             f'{word[1]} ms with its thread ended in place); the exec-settle rounds: {on_ap}, the space '
                             f'the exec left still held at the wait4 in {opened} of {len(read)}, each settled reading '
                             f'within 64 kB of the reading 500 ms on (settled in at most '
                             f'{max(kv(x, "settle-ms") for _r, x in read)} ms); {on0}; no panic')
elif a.kind == 'share':
    # SMP-SHARE: N + 1 threads spin on the N processors that run threads, three rounds of a second; each thread's part of
    # the round's processor time against the fair 1/(N + 1). Each thread reads its own processor time at the round's
    # edges (getrusage(RUSAGE_THREAD): the kernel's TSC cycles run by that thread), so the part is its time on a
    # processor over its own interval, against the threads' mean. A scheduler that let a processor keep one thread
    # while the others took turns on CPU 0 would give that thread 1/2 of the time at 2 and the other two 1/4 each, 0.75
    # of fair. Held where the CPU shares are (SHARES): under KVM with a host CPU for each processor, every thread at
    # least 0.85 of fair time. Each thread's progress (its own counter) is printed beside its time, never gated: on a
    # host whose CPUs are not equal (two guest processors on one core's two threads) progress follows the host's cycles,
    # not the scheduler (rec-01a976f6: every processor's ring-3 ticks equal, progress 1.73 for the thread alone on a
    # fast processor, 0.80 for those sharing the slower three). A thread with no progress is red anywhere, and a round
    # without every thread's time is red. The looks (/proc/pax-cpus after each 10 ms sleep) are printed as samples taken
    # at timer wakes, which say nothing of where a thread lives.
    why, info = [], []
    sh = lines('SMP-SHARE')
    hdr = [x for x in sh if re.match(r'round \d+ threads \d+ ', x)]
    done = 'SMP-SHARE done' in text
    if not done or len(hdr) != 3:
        why.append(f'{len(hdr)} of 3 rounds' + ('' if done else ', no `SMP-SHARE done`'))
    worst = wprog = None
    for x in hdr:
        r, t, pn = kv(x, 'round'), kv(x, 'threads'), kv(x, 'processors')
        if pn != N or t != N + 1:
            why.append(f'round {r}: {t} threads on {pn} processors that run threads, want {N + 1} on {N}')
            continue
        th = [y for y in sh if re.match(rf'round {r} thread \d+ ', y)]
        counts = [kv(y, 'count') for y in th]
        if len(th) != t or not all(isinstance(c, int) for c in counts):
            why.append(f'round {r}: {len(th)} thread lines for {t} threads')
            continue
        tm = {kv(y, 'time'): (kv(y, 'cpu-us'), kv(y, 'wall-us')) for y in sh if re.match(rf'round {r} time \d+ ', y)}
        fr = [tm[i][0] / tm[i][1] if i in tm and isinstance(tm[i][0], int) and isinstance(tm[i][1], int) and tm[i][1] > 0
              else None for i in range(t)]
        tot = sum(counts)
        prog = [c * t / tot if tot else 0.0 for c in counts]
        ons = []
        for y in th:
            m = re.search(r' on (\S+)$', y)
            ons.append(m[1] if m else '-')
        for i, c in enumerate(counts):
            if c == 0:
                why.append(f'round {r}: thread {i} made no progress (looks by processor {ons[i]})')
        if None in fr:
            why.append(f'round {r}: {sum(f is not None for f in fr)} time lines for {t} threads')
            continue
        mean = sum(fr) / t
        times = [f / mean if mean else 0.0 for f in fr]
        for i in range(t):
            if TIMED and times[i] < 0.85:
                why.append(f'round {r}: thread {i} had {times[i]:.2f} of its fair share of processor time (1/{t}), '
                           f'under 0.85 (its progress {prog[i]:.2f}); looks by processor {ons[i]}')
        worst = min(times) if worst is None else min(worst, min(times))
        wprog = min(prog) if wprog is None else min(wprog, min(prog))
        info.append(f'round {r}: each thread\'s part of processor time against the fair 1/{t} '
                    f'{[round(q, 2) for q in times]}, of the progress {[round(q, 2) for q in prog]}; the looks (samples '
                    f'at timer wakes, one phase of the turn, not where a thread lives) by processor {ons}')
    if not TIMED:
        info.append(SHARES)
    bad = bad_lines()
    if bad:
        why.append(f'the kernel said: {bad[:3]}')
    if why:
        fail('SMP-SHARE', '; '.join(why[:6]), why[6:] + info)
    else:
        ok('SMP-SHARE', f'3 rounds of {N + 1} threads on {N} processors, every thread at least {worst:.2f} of its fair '
                        f'share of processor time' + ('' if TIMED else ' (printed)') + f' (its progress at least '
                        f'{wprog:.2f}); ' + '; '.join(info))
elif a.kind == 'sigprompt':
    # SIG-PROMPT: a signal raised on one processor taken by a thread running on another at that thread's next return
    # to ring 3, whatever the return's fast way skips (the probe's `sigprompt` mode): SP_SAMPLES raises of each case,
    # each taken, by the second thread, as the signal sent; the loop's handler at most SP_CALLS calls past the count
    # read as the raise returned (a count, not a time: held under TCG too), the spinner's within SP_US (timed).
    why, info = [], []
    done = re.search(r'^SMP-SIGPROMPT done samples (\d+) status (\S+)$', text, re.M)
    if not done:
        why.append('no `SMP-SIGPROMPT done`' + (': no second thread' if 'SMP-SIGPROMPT no second thread' in text else ''))
    elif done[2] != '0x0':
        why.append(f'the process ended with status {done[2]}, 0x0 wanted')
    n = int(done[1]) if done else SP_SAMPLES
    if n != SP_SAMPLES:
        why.append(f'{n} raises of each case, {SP_SAMPLES} wanted')
    worst = {}
    for case, sig in SP_CASES:
        got = [x for x in lines('SMP-SIGPROMPT') if re.match(rf'{case} \d+ ', x)]
        if len(got) != n:
            why.append(f'{case}: {len(got)} raises printed of {n}')
        for x in got:
            k = kv(x, case.split()[1])
            if kv(x, 'taken') == 'no':
                why.append(f'{case} {k}: no handler ran within a second of the raise')
                continue
            if kv(x, 'tid-ok') != 'yes' or kv(x, 'sig') != sig:
                why.append(f'{case} {k}: taken by another thread or as another signal: `{x}`')
            if case.startswith('call'):
                at, after, before = kv(x, 'at'), kv(x, 'after'), kv(x, 'before')
                if not all(isinstance(v, int) for v in (at, after, before)):
                    why.append(f'{case} {k}: a line not read: `{x}`')
                    continue
                worst[case] = max(worst.get(case, at - after), at - after)
                if at - after > SP_CALLS or at < before:
                    why.append(f'{case} {k}: taken at call {at}, {at - after} past the {after} read as the raise '
                               f'returned ({before} before it), {SP_CALLS} at most')
            else:
                us = kv(x, 'latency-us')
                if not isinstance(us, int):
                    why.append(f'{case} {k}: a line not read: `{x}`')
                    continue
                worst[case] = max(worst.get(case, us), us)
                if TIMED and us > SP_US:
                    why.append(f'{case} {k}: taken {us} us after the raise, {SP_US} at most')
    if not TIMED:
        info.append(UNTIMED)
    bad = bad_lines()
    if bad:
        why.append(f'the kernel said: {bad[:3]}')
    if why:
        fail('SIG-PROMPT', '; '.join(why[:6]), why[6:] + info)
    else:
        ok('SIG-PROMPT', f'{n} raises of each, every one taken by the second thread as sent: in the getppid loop at most '
                         f'{max(worst.get("call thread", 0), worst.get("call process", 0))} calls past the raise\'s return '
                         f'({SP_CALLS} allowed), at the spinner within '
                         f'{max(worst.get("spin thread", 0), worst.get("spin process", 0))} us'
                         + (f' ({SP_US} allowed)' if TIMED else f' (printed: {UNTIMED})'))
elif a.kind == 'wake':
    # pax#852: where a thread woken by a deadline, a futex or an object joins the queue, and how long a sleep is; each
    # row counts events (ticks crossed, dispatches, RESCHEDs), never time, so each is held under TCG as under KVM
    WAKE = re.compile(r'^testwords: wake tid (\d+) timed (\d+) gap-sum (\d+) gap-max (\d+) gaps 0:(\d+) 1:(\d+) 2:(\d+) '
                      r'3-7:(\d+) 8-15:(\d+) 16\+:(\d+) urgent (\d+) resched-busy (\d+) resched-idle (\d+) '
                      r'dispatches (\d+)(?: tail (\d+) kernel (\d+) norate (\d+) short (\d+) burst (\d+) starved (\d+) '
                      r'burst-us (\d+)-(\d+)(?: burst-only (\d+) none (\d+) urgent-gap-max (\d+))?)?$', re.M)
    wk = {}
    for m in WAKE.finditer(text):
        v = [int(x) if x is not None else None for x in m.groups()]
        wk[v[0]] = dict(timed=v[1], sum=v[2], max=v[3], gaps=v[4:10], urgent=v[10], busy=v[11], idle=v[12], disp=v[13],
                        tail=None if v[14] is None else dict(n=v[14], kernel=v[15], norate=v[16], short=v[17],
                                                             burst=v[18], starved=v[19], us=(v[20], v[21]),
                                                             bonly=v[22], none=v[23], umax=v[24]))
    done = 'SMP-WAKE done' in text
    bad = bad_lines()
    common = ([] if done else ['no `SMP-WAKE done`']) + ([f'the kernel said: {bad[:3]}'] if bad else [])

    def wake_phase(name):
        m = re.search(rf'^SMP-WAKE phase {name} tid (-?\d+) rounds (\d+) (\w+) (\d+) done (yes|no)$', text, re.M)
        return (int(m[1]), int(m[2]), int(m[4]), m[5] == 'yes') if m else None

    def gaps(c):
        g = c['gaps']
        return f'0:{g[0]} 1:{g[1]} 2:{g[2]} 3-7:{g[3]} 8-15:{g[4]} 16+:{g[5]}'

    def tail(c):
        # pax#852: the timed wakes that joined the tail and why (kernel/sched's `tail_why`), printed, never judged
        tl = c['tail']
        if tl is None:
            return ''
        us = f' (runs {tl["us"][0]}-{tl["us"][1]} us)' if tl['burst'] else ''
        ext = '' if tl['bonly'] is None else (f', burst alone {tl["bonly"]}, no reason {tl["none"]}; urgent ones '
                                               f'taken within {tl["umax"]} dispatches')
        return (f'; tail {tl["n"]}: kernel thread {tl["kernel"]}, no TSC rate {tl["norate"]}, short wait {tl["short"]}, '
                f'burst {tl["burst"]}{us}, starved {tl["starved"]}{ext}')

    # SLEEP-TICKS
    why = list(common)
    m = re.search(r'^SMP-WAKE sleep rounds (\d+) ticks 0:(\d+) 1:(\d+) 2:(\d+) 3\+:(\d+) min (\d+)$', text, re.M)
    if not m:
        why.append('no `SMP-WAKE sleep` line')
        hist = ''
    else:
        rounds, z0, z1, z2, z3, least = (int(x) for x in m.groups())
        hist = f'tick boundaries crossed 0:{z0} 1:{z1} 2:{z2} 3+:{z3} in {rounds} rounds'
        if z0 + z1 + z2 + z3 != rounds or rounds < 20:
            why.append(f'{z0 + z1 + z2 + z3} rounds counted of {rounds}, want 20')
        if z0:
            why.append(f'{z0} 1 ms sleeps crossed no tick boundary: shorter than asked against the clock')
        if least != 1 and not z0:
            why.append(f'a 1 ms sleep started just after a tick crossed at least {least} tick boundaries, want 1 '
                       f'(the first tick after its deadline)')
    if why:
        fail('SLEEP-TICKS', '; '.join(why) + (f'; {hist}' if hist else ''))
    else:
        ok('SLEEP-TICKS', f'a 1 ms sleep started just after a tick ends at the first tick after its deadline: {hist}')

    # WAKE-DISPATCHES
    why, info = list(common), []
    sp = re.search(r'^SMP-WAKE spinners (\d+) started (\d+) processors (\d+)$', text, re.M)
    want_spin = min(2 * N, 32)
    if not sp:
        why.append('no `SMP-WAKE spinners` line')
    elif (int(sp[1]), int(sp[2]), int(sp[3])) != (want_spin, want_spin, N):
        why.append(f'{sp[2]} of {sp[1]} spinners started on {sp[3]} processors, want {want_spin} on {N}')
    exempt = {}  # pax#852: the TSC-only tail wakes the allowance absorbed, by phase
    for name, least in (('timeout', 20), ('futex', 10)):
        exempt[name] = 0
        ph = wake_phase(name)
        if not ph:
            why.append(f'no `SMP-WAKE phase {name}` line')
            continue
        c = wk.get(ph[0])
        if not ph[3]:
            why.append(f'{name}: the phase did not end')
        if c is None:
            why.append(f'{name}: no `testwords: wake tid {ph[0]}` line (a test kernel says it)')
            continue
        runs = sum(c['gaps'])
        info.append(f'{name}: {c["timed"]} timed wakes, {runs} runs after one; dispatches before the run: most '
                    f'{c["max"]}, mean {c["sum"] / runs if runs else 0:.1f}, {gaps(c)}; urgent {c["urgent"]}{tail(c)}')
        tl = c['tail']
        ext = tl is not None and tl['bonly'] is not None
        if tl is not None and c['timed'] != c['urgent'] + tl['n']:
            why.append(f'{name}: {c["timed"]} timed wakes, {c["urgent"]} urgent and {tl["n"]} at the tail: the '
                       f'test kernel\'s counts disagree')
        if ext and tl['none']:
            why.append(f'{name}: {tl["none"]} timed wakes joined the tail with no reason kernel/sched\'s `tail_why` '
                       f'names (it judged them interactive)')
        if ext and tl['umax'] > 1:
            why.append(f'{name}: a timed wake that joined urgent waited {tl["umax"]} dispatches, want at most 1')
        if c['timed'] < least or runs < least:
            why.append(f'{name}: {c["timed"]} timed wakes and {runs} runs after one, want at least {least}')
        # pax#852: where timed bounds are not gated, a wake kept at the tail by its run before the wait alone (the
        # TSC's cycles, which run on while the host does not run the processor) is printed: under KVM up to a quarter,
        # under TCG (the TSC follows the host's clock while it emulates) uncapped while some timed wake joined urgent
        excused = (c['max'] > 1 and ext and not TIMED and tl['n'] == tl['bonly'] and tl['umax'] <= 1
                   and (4 * tl['bonly'] <= c['timed'] if KVM else c['urgent'] > 0))
        if excused:
            exempt[name] = tl['bonly']
            info.append(f'{name}: {tl["bonly"]} timed wakes kept the tail for their run before the wait alone '
                        f'({tl["us"][0]}-{tl["us"][1]} us of TSC), printed, not gated: {UNTIMED}')
        elif c['max'] > 1:
            more = ''
            if ext and not TIMED and tl['n'] == tl['bonly'] and tl['bonly'] and KVM:
                more = f' ({tl["bonly"]} kept the tail for their run alone: more than a quarter of {c["timed"]})'
            elif ext and not TIMED and tl['n'] == tl['bonly'] and tl['bonly'] and not c['urgent']:
                more = (f' (all {tl["bonly"]} kept the tail for their run alone: no timed wake joined urgent, the credit '
                        f'never granted)')
            why.append(f'{name}: up to {c["max"]} dispatches between a timed wake and the woken thread\'s run '
                       f'(mean {c["sum"] / runs if runs else 0:.1f}), want at most 1{more}')
    # pax#852: every wake boot says how much the TSC-only allowance absorbed (0 where timed bounds are gated: none is
    # allowed there)
    print(f'INFO WAKE-DISPATCHES {tag}: TSC-only exemptions {sum(exempt.values())} '
          f'({", ".join(f"{k} {v}" for k, v in exempt.items())}); '
          + ('none allowed: timed bounds gated' if TIMED else f'allowed up to a quarter of a phase: {UNTIMED}' if KVM
             else f'printed, not capped while some timed wake joins urgent: {UNTIMED}'))
    if why:
        fail('WAKE-DISPATCHES', '; '.join(why), info)
    else:
        ok('WAKE-DISPATCHES', f'beside {want_spin} spinners on {N} processors, a thread woken by its deadline or a futex '
                              f'runs at the next dispatch: ' + '; '.join(info))

    # URGENT-RESCHED
    why, info = list(common), []
    ph = wake_phase('pty')
    refused = re.search(r'^SMP-WAKE phase pty refused (-?\d+)$', text, re.M)
    if refused:
        why.append(f'the pty was refused ({refused[1]})')
    elif not ph:
        why.append('no `SMP-WAKE phase pty` line')
    else:
        c = wk.get(ph[0])
        if not ph[3]:
            why.append('pty: the phase did not end')
        if c is None:
            why.append(f'pty: no `testwords: wake tid {ph[0]}` line (a test kernel says it)')
        else:
            info.append(f'the reader read {ph[2]} of {ph[1]} bytes; urgent wakes {c["urgent"]}, RESCHEDs for it to busy '
                        f'processors {c["busy"]}, to idle ones {c["idle"]}')
            if c['urgent'] < 20:
                why.append(f'{c["urgent"]} urgent wakes of the reader, want at least 20')
            if c['idle']:
                why.append(f'{c["idle"]} RESCHEDs for the reader went to an idle processor: the scene had one')
            if c['busy'] != c['urgent']:
                why.append(f'{c["busy"]} RESCHEDs to busy processors for {c["urgent"]} urgent wakes with every processor '
                           f'busy, want exactly one each')
    if why:
        fail('URGENT-RESCHED', '; '.join(why), info)
    else:
        ok('URGENT-RESCHED', 'with every processor busy, each urgent wake of the pty\'s reader interrupted exactly one: '
                             + '; '.join(info))
elif a.kind in ('nosmp', 'one', 'cap1', 'detail'):
    row = {'nosmp': 'SMP-NOSMP', 'one': 'SMP-ONE', 'cap1': 'SMP-CAP', 'detail': 'SMP-ONE'}[a.kind]
    started = N if a.kind == 'cap1' else 1
    why = active_facts(p0, 1, started, False)
    boot = re.findall(r'^cpus: .*$', text, re.M)
    if a.kind == 'nosmp':
        want = f'cpus: application processors left parked {N - 1} of {N - 1} (nosmp)'
        if boot != [want]:
            why.append(f'boot lines {boot}, want [{want!r}]')
        ds = [parse_dump(d) for d in dumps()]
        lo, size = symbols().get('pax_ap_park', (0, 0)) if accel() == 'tcg' else (0, 0)
        if not ds or len(ds[0]) != N:
            why.append(f'register dumps: {len(ds)}, processors in the first: {len(ds[0]) if ds else 0}')
        else:
            inside = [k for k, c in sorted(ds[0].items()) if k and (c['rip'] is None or c['rip'] >= KERNEL)
                      and not (lo <= (c['rip'] or 0) < lo + size and c['hlt'] == 1 and c['rfl'] is not None
                               and not c['rfl'] & 0x200)]
            if inside:
                why.append(f'application processors in the kernel: {inside}')
    elif a.kind in ('one', 'detail'):
        if boot:
            why.append(f'boot lines {boot}, want none')
    else:
        cpus = p0['cpus'] if p0 else {}
        idle = [i for i in range(1, N) if cpus.get(i, {}).get('state') != 'idle' or cpus[i]['cur'] != 'idle']
        if idle:
            why.append(f'processors past the cap not idle in PAX: {[(i, cpus.get(i)) for i in idle]}')
    if 'SMP-PROBE done' not in text:
        why.append('no `SMP-PROBE done`')
    if why:
        fail(row, why[0], why[1:])
    else:
        ok(row, {'nosmp': f'{N - 1} left parked, started 1, active 1', 'one': 'no cpus: line, started 1, active 1',
                 'detail': 'no cpus: line, started 1, active 1',
                 'cap1': f'active 1, {N - 1} processors idle in PAX'}[a.kind])
    # SMP-REFUSE: the probe's `one` mode, in each of these boots (one processor runs threads)
    refuse = {x.split()[0]: x for x in lines('SMP-REFUSE') if x.split()[0] != 'done'}
    rwhy = [f'{w} not refused: {refuse.get(w, "no line")}' for w in ('write-ro', 'fetch-nx', 'kernel-read')
            if 'refused yes status 0xb00' not in refuse.get(w, '')]
    if 'SMP-REFUSE done' not in text:
        rwhy.append('no `SMP-REFUSE done`')
    if rwhy:
        fail('SMP-REFUSE', rwhy[0], rwhy[1:])
    else:
        ok('SMP-REFUSE', 'a write to a read-only page, a fetch without PROT_EXEC and a read of the kernel half: SIGSEGV each')
    # KLOCK-HELD-FUTEX: the probe's futex calls of known outcome between its reads `futex-0` and `futex-1` (nothing
    # else on the processor calls futex meanwhile), each outcome's count over the window exact. Silent for a probe
    # before them.
    fxr = dict(held_reads())
    if 'SMP-FUTEX done' in text or 'futex-0' in fxr:
        fwhy = [] if 'SMP-FUTEX done' in text else ['no `SMP-FUTEX done`']
        for k in ('futex-0', 'futex-1'):
            h = fxr.get(k)
            if h is None:
                fwhy.append(f'no `{k}` read')
            elif isinstance(h, str):
                fwhy.append(f'`{k}`: {h}')
            elif h['futex'] is None:
                fwhy.append(f'`{k}`: no `klock-held futex` line')
        if not fwhy:
            want = dict(wake0=100, wake=0, woken=0, eagain=50, passed=10, parked=3, timedout=3, error=0, scanned=0)
            d = {k: fxr['futex-1']['futex'][k] - fxr['futex-0']['futex'][k] for k in FUTEX_OUTCOMES}
            off = [f'{k} {d[k]} (want {want[k]})' for k in FUTEX_OUTCOMES if d[k] != want[k]]
            if off:
                fwhy.append('over the window ' + ', '.join(off))
        if fwhy:
            fail('KLOCK-HELD-FUTEX', fwhy[0], fwhy[1:])
        else:
            ok('KLOCK-HELD-FUTEX', 'over the window: 100 wakes with no waiter, 50 waits whose word differed, 10 whose '
                                   'deadline had passed, 3 parked and timed out; nothing else')
    # RET-FAST: the probe's getppid calls between its reads `ret-0` and `ret-1`, nothing pending: the walk skipped for
    # RET_PCT percent of them at least (every return to ring 3 is counted, so the window's other returns only add). Silent
    # for a probe before them.
    if 'SMP-RETFAST done' in text or 'ret-0' in fxr:
        done = re.search(r'^SMP-RETFAST done calls (\d+)$', text, re.M)
        rwhy = [] if done else ['no `SMP-RETFAST done calls N`']
        for k in ('ret-0', 'ret-1'):
            h = fxr.get(k)
            if h is None:
                rwhy.append(f'no `{k}` read')
            elif isinstance(h, str):
                rwhy.append(f'`{k}`: {h}')
            elif h['ways'] is None:
                rwhy.append(f'`{k}`: no `klock-held ret-ways` line')
        if not rwhy:
            calls = int(done[1])
            fast = fxr['ret-1']['ways']['fast'] - fxr['ret-0']['ways']['fast']
            full = fxr['ret-1']['ways']['full'] - fxr['ret-0']['ways']['full']
            want = (calls * RET_PCT + 99) // 100
            if fast < want:
                rwhy.append(f'over the window {fast} returns fast and {full} walked for {calls} calls: fewer than '
                            f'{want} fast')
        if rwhy:
            fail('RET-FAST', rwhy[0], rwhy[1:])
        else:
            ok('RET-FAST', f'over the window {fast} returns fast and {full} walked for {calls} calls '
                           f'(at least {want} fast wanted)')
    # RET-MASK: the mask changes between the reads `mask-0` and `mask-1`, nothing pending; then the signals raised while
    # blocked. Silent for a probe before them.
    if 'SMP-RETMASK' in text or 'mask-0' in fxr:
        done = re.search(r'^SMP-RETMASK done calls (\d+)$', text, re.M)
        mwhy = [] if done else ['no `SMP-RETMASK done calls N`']
        for k in ('mask-0', 'mask-1'):
            h = fxr.get(k)
            if h is None:
                mwhy.append(f'no `{k}` read')
            elif isinstance(h, str):
                mwhy.append(f'`{k}`: {h}')
            elif h['ways'] is None:
                mwhy.append(f'`{k}`: no `klock-held ret-ways` line')
        got = re.findall(r'^SMP-RETMASK sample (\d+) (thread|process) start (\d+) held (\d+) after (\d+)$', text, re.M)
        if [(int(g[0]), g[1]) for g in got] != [(k, 'process' if k % 2 else 'thread') for k in range(MASK_SAMPLES)]:
            mwhy.append(f'{len(got)} raises printed in order, {MASK_SAMPLES} wanted, the thread\'s and the process\'s in turn')
        for k, kind, start, held, after in got:
            if held != start:
                mwhy.append(f'raise {k} ({kind}): taken while blocked')
            elif int(after) > int(start) + 1:
                mwhy.append(f'raise {k} ({kind}): {int(after) - int(start)} signals taken at the unblocking call, one wanted')
            elif after == start:
                mwhy.append(f'raise {k} ({kind}): not taken when the unblocking call had returned')
        if done and not any('mask-' in w for w in mwhy):
            calls = int(done[1])
            fast, full = (fxr['mask-1']['ways'][w] - fxr['mask-0']['ways'][w] for w in ('fast', 'full'))
            want = (calls * RET_PCT + 99) // 100
            if fast < want:
                mwhy.insert(0, f'over the window {fast} returns fast and {full} walked for {calls} mask changes with nothing '
                               f'pending: fewer than {want} fast')
        if mwhy:
            fail('RET-MASK', mwhy[0], mwhy[1:])
        else:
            ok('RET-MASK', f'over the window {fast} returns fast and {full} walked for {calls} mask changes with nothing pending '
                           f'(at least {want} fast wanted); {len(got)} signals raised while blocked, each held back and then '
                           f'taken by the unblocking call\'s return')
    not_asked([r for r in ROWS
               if r not in (row, 'SMP-REFUSE', 'KLOCK-WAIT-SAMPLE', 'KLOCK-HELD-SAMPLE', 'KLOCK-HELD-FUTEX', 'RET-FAST', 'RET-MASK',
                            'KLOCK-HELD-CALLS', 'KLOCK-HELD-HIST', 'KLOCK-HELD-INNER', 'KLOCK-DETAIL-OFF')
               and not (r == 'KLOCK-WAIT-ZERO' and a.kind != 'cap1')],
              'one processor: not asked')
elif a.kind == 'cap2':
    c = a.cap or 2
    why = active_facts(p0, c, N, True)
    cpus = p0['cpus'] if p0 else {}
    past = [i for i in range(c, N) if cpus.get(i, {}).get('state') != 'idle']
    if past:
        why.append(f'processors past the cap not on the idle line: {[(i, cpus.get(i)) for i in past]}')
    rw, info = run_check(N, 1, cap=c)
    why += rw
    if why:
        fail('SMP-CAP', why[0], why[1:] + info)
    else:
        ok('SMP-CAP', f'active {c} of {N}; {"; ".join(info)}')
    # SMP-DEAD: a thread another processor's exit_group ended while it ran is never run again.
    dead = re.findall(r'^SMP-DEAD round (\d+) status (\S+) running (\d+) revived (\d+)$', text, re.M)
    dwhy = []
    if 'SMP-DEAD done' not in text or len(dead) != 3:
        dwhy.append(f'{len(dead)} rounds of 3 and `SMP-DEAD done` {"seen" if "SMP-DEAD done" in text else "missing"}')
    wrong = [(r, s) for r, s, _g, _v in dead if s != '0x700']
    if wrong:
        dwhy.append(f'statuses {wrong}, want 0x700 each (0xdead: no status in 2 s)')
    back = [(r, v) for r, _s, _g, v in dead if v != '0']
    if back:
        dwhy.append(f'a thread of the ended group current again after its status: {back}')
    alone = [(r, g) for r, _s, g, _v in dead if int(g) < c]
    if alone:
        dwhy.append(f'the group seen on fewer than {c} processors before its exit: {alone}')
    bad = bad_lines()
    if bad:
        dwhy.append(f'the kernel said: {bad[:3]}')
    if dwhy:
        fail('SMP-DEAD', dwhy[0], dwhy[1:])
    else:
        ok('SMP-DEAD', f'three exit_groups with a sibling running on another processor: status 0x700 each, '
                       f'none of the group current again')
elif a.kind == 'trace':
    gate = None if p0 and p0['active'] == N and p0['started'] == N else \
        f'active {p0["active"] if p0 else None} of {N} (started {p0["started"] if p0 else None}): one processor runs threads'
    # SMP-TRACE-EXIT: a traced thread running on another processor when its group exits stops for its tracer itself
    tx = lines('SMP-TRACE-EXIT')
    rounds = [x for x in tx if x.startswith('round ')]
    why, info = [], []
    if 'SMP-TRACE-EXIT done' not in text or len(rounds) != 10:
        why.append(f'{len(rounds)} rounds of 10 and {"`SMP-TRACE-EXIT done`" if "SMP-TRACE-EXIT done" in text else "no `SMP-TRACE-EXIT done`"}')
    for x in rounds:
        r, v = kv(x, 'round'), x.split()[2]
        at = f'round {r} ({v})'
        if kv(x, 'failed-at') not in ('none', 'exit'):
            early = kv(x, 'failed-at') in ('fork', 'initial-stop', 'options', 'clone', 'resume')
            why.append(f'{at}: failed at the {kv(x, "failed-at")}' + (' (before the group\'s exit)' if early else ''))
            if early:
                continue
        if N > 1 and not (isinstance(kv(x, 'thread-cpu'), int) and kv(x, 'thread-cpu') >= 0):
            why.append(f'{at}: the thread was not seen on another processor before its group\'s exit (the case not set up)')
        if kv(x, 'exit-stops') != 2 or kv(x, 'leader') != '0x6057f' or kv(x, 'thread') != '0x6057f':
            missing = [w for w in ('leader', 'thread') if kv(x, w) != '0x6057f']
            why.append(f'{at}: {kv(x, "exit-stops")} PTRACE_EVENT_EXIT stop of 2 reported within 2 s '
                       f'(the {" and ".join(missing)}\'s {"missing" if all(kv(x, w) == "-" for w in missing) else "wrong"})')
            continue
        if kv(x, 'ran-after') != 0:
            c = kv(x, 'current-after')
            why.append(f'{at}: the thread made {kv(x, "ran-after")} spins in the 20 ms after its PTRACE_EVENT_EXIT stop was '
                       f'reported' + (f' (current on processor {c})' if isinstance(c, int) else ''))
        elif isinstance(kv(x, 'current-after'), int):
            why.append(f'{at}: the thread current on processor {kv(x, "current-after")} after its stop was reported')
        if kv(x, 'deaths') != 2 or not x.split(' statuses ')[1].startswith('0x2500 0x2500 ') or kv(x, 'echild') != -10:
            why.append(f'{at}: {kv(x, "deaths")} death of 2 reported within 2 s of the CONTs '
                       f'(statuses {" ".join(x.split(" statuses ")[1].split()[:2])}, then {kv(x, "echild")}, want -10)')
    bad = bad_lines()
    if bad:
        why.insert(0, f'the kernel said: {bad[:3]}')
    cpus = [kv(x, 'thread-cpu') for x in rounds]
    info.append(f'the thread\'s processor at each exit {cpus}')
    if gate:
        fail('SMP-TRACE-EXIT', gate, why + info)
    elif why:
        fail('SMP-TRACE-EXIT', '; '.join(why[:4]), why[4:] + info)
    else:
        spins = sum(1 for x in rounds if x.split()[2] == 'spin')
        ok('SMP-TRACE-EXIT', f'{len(rounds)} rounds ({spins} spinning, {len(rounds) - spins} in a system-call loop): '
                             f'both threads\' PTRACE_EVENT_EXIT reported, the thread stopped when reported (no spin after, '
                             f'current nowhere), both deaths after the CONTs; {info[0]}')
    # SMP-TRACE-INT: a PTRACE_INTERRUPT reaches a seized tracee running on another processor at once
    if N == 1:
        not_asked(['SMP-TRACE-INT'], 'one processor: not asked')
    else:
        ti = lines('SMP-TRACE-INT')
        ir = [x for x in ti if x.startswith('round ')]
        why = []
        if 'SMP-TRACE-INT done' not in text or len(ir) != 9:
            why.append(f'{len(ir)} interrupts of 9 and {"`SMP-TRACE-INT done`" if "SMP-TRACE-INT done" in text else "no `SMP-TRACE-INT done`"}')
        for x in ir:
            k = kv(x, 'round')
            if not (isinstance(kv(x, 'cpu'), int) and kv(x, 'cpu') >= 0):
                why.append(f'round {k}: the tracee not seen on another processor before its interrupt')
            if kv(x, 'req') != 0 or kv(x, 'status') != '0x80057f':
                why.append(f'round {k}: status {kv(x, "status")}, want 0x80057f (PTRACE_EVENT_STOP), the request\'s return {kv(x, "req")}')
            if kv(x, 'cont') != 0 or kv(x, 'ran') != 'yes':
                why.append(f'round {k}: not running 20 ms after its CONT (the CONT said {kv(x, "cont")})')
        if bad:
            why.insert(0, f'the kernel said: {bad[:3]}')
        lat = [kv(x, 'us') for x in ir if isinstance(kv(x, 'us'), int)]
        fast = sum(1 for u in lat if u <= 2000)
        if TIMED and len(lat) == 9 and fast < 8:
            why.append(f'{fast} of 9 PTRACE_INTERRUPT stops within 2 ms (8 wanted under KVM)')
        figs = f'latencies {lat} us' + ('' if TIMED else f'; {UNTIMED}')
        if gate:
            fail('SMP-TRACE-INT', gate, why + [figs])
        elif why:
            fail('SMP-TRACE-INT', '; '.join(why[:4]), why[4:] + [figs])
        else:
            ok('SMP-TRACE-INT', f'nine interrupts of a seized tracee running on another processor, each a '
                                f'PTRACE_EVENT_STOP, the tracee running again after each CONT; {figs}')
    # SMP-STOPWRITE: after SIGSTOP at most one write already in progress completes, never two, and none after the stop
    # has taken effect
    sr = [x for x in lines('SMP-STOPWRITE') if x.startswith('round ')]
    why = []
    if 'SMP-STOPWRITE done' not in text or len(sr) != 24:
        why.append(f'{len(sr)} rounds of 24 and {"`SMP-STOPWRITE done`" if "SMP-STOPWRITE done" in text else "no `SMP-STOPWRITE done`"}')
    for x in sr:
        settle, b, t = kv(x, 'settle'), kv(x, 'bytes-after'), kv(x, 'turns-after')
        at = f'round {kv(x, "round")} (settle {settle} ms)'
        wc = cpu(kv(x, 'writer-cpu'))
        if N > 1 and (wc is None or wc == cpu(kv(x, 'me-cpu'))):
            why.append(f'{at}: the writer not seen on another processor in 2 s of looking ({kv(x, "looks")} looks; '
                       f'the case not set up)')
        if settle == 0 and not (isinstance(b, int) and b <= 1):
            why.append(f'{at}: {b} bytes written after the stop (at most the one write in progress)')
        elif settle != 0 and (b != 0 or t != 0):
            why.append(f'{at}: {b} bytes and {t} ring-3 turns after the stop had taken effect (none)')
        if kv(x, 'stop-status') != '0x137f' or kv(x, 'cont-status') != '0xffff':
            why.append(f'{at}: stop status {kv(x, "stop-status")} and continue status {kv(x, "cont-status")} '
                       f'(0x137f and 0xffff)')
        if not (isinstance(kv(x, 'bytes-resumed'), int) and kv(x, 'bytes-resumed') > 0):
            why.append(f'{at}: no byte in the 30 ms after SIGCONT (the writer not writing again)')
    if bad:
        why.insert(0, f'the kernel said: {bad[:3]}')
    at_once = [kv(x, 'bytes-after') for x in sr if kv(x, 'settle') == 0]
    looks = [kv(x, 'looks') for x in sr if isinstance(kv(x, 'looks'), int)]
    bounded = [kv(x, 'drains-bounded') for x in sr if isinstance(kv(x, 'drains-bounded'), int)]
    figs = (f'drained at once, the bytes after each stop {at_once} ({sum(1 for v in at_once if v == 1)} of '
            f'{len(at_once)} a write in progress); drained 50 ms on, '
            f'{[kv(x, "bytes-after") for x in sr if kv(x, "settle") != 0]}; the set-up\'s looks '
            f'{"most " + str(max(looks)) + ", " + str(sum(1 for v in looks if v > 1)) + " rounds more than one" if looks else "not printed"}; '
            f'drains ended at their bound, the pipe never empty: '
            f'{str(sum(bounded)) + " in " + str(sum(1 for v in bounded if v)) + " rounds" if bounded else "not printed"}')
    if gate:
        fail('SMP-STOPWRITE', gate, why + [figs])
    elif why:
        fail('SMP-STOPWRITE', '; '.join(why[:4]), why[4:] + [figs])
    else:
        ok('SMP-STOPWRITE', f'{len(sr)} stops of a process writing a pipe on another processor: at most the one write in '
                            f'progress completed after each, none once the stop had taken effect, each stop and '
                            f'continue reported, the writer writing again; {figs}')
    # SMP-STOPWRITE-BOUND (pax#1015): the rounds' drain returns by itself against a writer that keeps the pipe full
    if N == 1:
        not_asked(['SMP-STOPWRITE-BOUND'], 'one processor: not asked')
    else:
        bl = [x for x in lines('SMP-STOPWRITE-BOUND') if x.startswith('filler-cpu ')]
        why = []
        if 'SMP-STOPWRITE-BOUND done' not in text or len(bl) != 1:
            why.append(f'{len(bl)} drains of 1 and '
                       f'{"`SMP-STOPWRITE-BOUND done`" if "SMP-STOPWRITE-BOUND done" in text else "no `SMP-STOPWRITE-BOUND done`"}')
        for x in bl:
            if kv(x, 'ended') != 'yes':
                why.append(f'the drain against a writer that keeps the pipe full did not return within 5 s (the filler '
                           f'wrote {kv(x, "written")} bytes meanwhile): it reads until the pipe is empty, and this pipe '
                           f'never empties')
            elif not (isinstance(kv(x, 'ms'), int) and kv(x, 'ms') <= 1000):
                why.append(f'the drain returned after {kv(x, "ms")} ms (1000 at most)')
        if bad:
            why.insert(0, f'the kernel said: {bad[:3]}')
        figs = (f'the filler on processor {kv(bl[0], "filler-cpu")}, the drainer on {kv(bl[0], "drainer-cpu")}, '
                f'{kv(bl[0], "bytes")} bytes in {kv(bl[0], "ms")} ms, {kv(bl[0], "written")} written' if bl else 'no drain line')
        if gate:
            fail('SMP-STOPWRITE-BOUND', gate, why + [figs])
        elif why:
            fail('SMP-STOPWRITE-BOUND', '; '.join(why[:4]), why[4:] + [figs])
        else:
            ok('SMP-STOPWRITE-BOUND', f'the rounds\' drain returned by itself against a writer that keeps the pipe full; {figs}')
elif a.kind == 'build':
    why = []
    act = re.findall(r'^BENCH ACTIVE (\S+)$', text, re.M)
    if N > 1 and (not act or act[0] != str(N)):
        why.append(f'active {act[0] if act else None} of {N}: one processor runs the jobs')
    out = re.findall(r'^OUTPUT (\S+) (\S+) trailer-sha1=([0-9a-f]{40})$', text, re.M)
    # pax#735: a line that starts OUTPUT and is not whole: a kernel console line printed between two of the program's
    # writes of it (the job's output was there; its line is not), named so a record says which and what came between
    torn = [ln for ln in text.splitlines() if ln.startswith('OUTPUT ')
            and not re.fullmatch(r'OUTPUT (\S+) (\S+) trailer-sha1=([0-9a-f]{40})', ln)]
    expected = json.loads(pathlib.Path(a.expected).read_text()) if a.expected else {}
    wrong = [o for o in out if expected.get(o[1]) != o[2]]
    if len(out) != 30 or wrong or len(expected) != 2 or torn:
        why.append(f'{len(out)} outputs (want 30), {len(wrong)} not the oracle\'s: {wrong[:2]}'
                   + (f'; {len(torn)} OUTPUT line(s) not whole, a console line inside (pax#735): '
                      f'{[ln[:160] for ln in torn[:2]]}' if torn else ''))
    tp = pathlib.Path(f'{a.serial}.times')
    times = json.loads(tp.read_text()) if tp.exists() else []
    one = [t for _r, j, t in times if j == 1]
    four = [t for _r, j, t in times if j == 4]
    if 'BENCH DONE' not in text or len(one) != 3 or len(four) != 3:
        why.append(f'batches timed: {len(one)} of one job, {len(four)} of four (3 each), BENCH DONE '
                   f'{"seen" if "BENCH DONE" in text else "missing"}')
        ratio = None
    else:
        ratio = min(four) / min(one)
    guest = re.findall(r'^BENCH END round=(\d+) jobs=(\d+) .*guest_wall_us=(\d+)', text, re.M)
    fig = (f'one job {min(one) * 1000:.0f} ms, four jobs {min(four) * 1000:.0f} ms (host, minimum of three), '
           f'{ratio:.2f}x; guest walls {[(int(j), int(w) // 1000) for _r, j, w in guest]} ms') if ratio else 'no figures'
    if N > 1 and ratio is not None:
        if a.scaling == 'gate' and not TIMED:
            why.append(f'the scaling bound is asked where it cannot hold ({UNTIMED})')
        elif a.scaling == 'gate' and ratio > 1.6:
            why.append(f'four jobs took {ratio:.2f} times one job\'s wall (1.6 at most)')
    if why:
        fail('SMP-BUILD', why[0], why[1:] + [fig])
    else:
        ok('SMP-BUILD', fig + ('' if a.scaling == 'gate' or N == 1 else '; the 1.6 bound is the scaling hold\'s (reported)'))
    # px166 (stage 3): on the test kernel, bench reads /proc/pax-klock before and after each batch; each job count's
    # three windows summed, printed (KLOCK-WAIT, KLOCK-HOLDS), never gated here (KLOCK-LEDGER is the ledger kind's)
    snaps, locks, snap_counts, snap_order = {}, {}, {}, []
    for mm in re.finditer(r'^BENCH KLOCK round=(\d+) jobs=(\d+) at=(before|after) begin\n(.*?)^BENCH KLOCK round=\1 '
                          r'jobs=\2 at=\3 end$', text, re.M | re.S):
        key = (int(mm[1]), int(mm[2]), mm[3])
        snap_counts[key] = snap_counts.get(key, 0) + 1
        snap_order.append(key)
        snaps[(int(mm[1]), int(mm[2]), mm[3])] = klock_parse(mm[4])
        locks[(int(mm[1]), int(mm[2]), mm[3])] = lock_parse(mm[4])  # stage 3a, unit 2: the lock ledger, where it is
    if snaps:
        hz, waits, holds = tsc_hz(), [], []
        mm_tot, mm_word = None, ''
        for j in sorted({k[1] for k in snaps}):
            ds = [klock_delta(snaps[(r, j, 'before')], snaps[(r, j, 'after')]) for r in range(3)
                  if snaps.get((r, j, 'before')) and snaps.get((r, j, 'after'))]
            if not ds:
                continue
            # pax#572: the batches' longest holds are their windows' where every read counts since the one before
            tot = dict(wall=sum(d['wall'] for d in ds), cpus={}, keys={}, window=all(d.get('window') for d in ds))
            for d in ds:
                for i, c in d['cpus'].items():
                    t = tot['cpus'].setdefault(i, dict(spin=0, fresh=0, cont=0, hold=0, closed=0))
                    for k in t:
                        t[k] += c[k]
                for name, k in d['keys'].items():
                    t = tot['keys'].setdefault(name, dict(hold=(0, 0), switched=0, kthread=0, spin=(0, 0), longest=None))
                    for kind in ('hold', 'spin'):
                        t[kind] = (t[kind][0] + k[kind][0], t[kind][1] + k[kind][1])
                    for kind in ('switched', 'kthread'):
                        t[kind] += k[kind]
                    if k.get('longest') is not None:
                        t['longest'] = max(t['longest'] or 0, k['longest'])
            word = {1: 'one job', 2: 'two jobs', 3: 'three jobs', 4: 'four jobs'}.get(j, f'{j} jobs')
            mm_tot, mm_word = tot, word  # the most jobs last (stage 3a, unit 2: MM-OFF-KLOCK)
            mm_pairs = [(locks[(r, j, 'before')], locks[(r, j, 'after')]) for r in range(3)
                        if locks.get((r, j, 'before')) and locks.get((r, j, 'after'))]
            if not tot['cpus']:
                waits = ['one processor: the ledger writes no cpu lines there, so no spin']
            else:
                waits.append(f'{word}: ' + ("spin over the batches' wall by processor " if not waits else '') +
                             f'{klock_wait(tot)}%')
            holds.append(f'{word}: ' + '; '.join(klock_holds(tot, hz)))
        ok('KLOCK-WAIT', '; '.join(waits) + ' (printed)')
        ok('KLOCK-HOLDS', ' | '.join(holds) + ' (printed)')
        # stage 3a, unit 2: brk and mmap together under 0.05 of the kernel lock's hold cycles at the most jobs
        if N == 1:
            not_asked(['MM-OFF-KLOCK'], "one processor, one job: the bound is four jobs'")
        elif mm_tot is not None:
            mm_off_klock(mm_tot, ('sys:12', 'sys:9'), f'{mm_word}: brk (sys:12) and mmap (sys:9)', '', 'in the batches')
        # stage 3a, unit 2 (the dev take before the record): LOCK-WAIT over the most jobs' batches, where the test
        # kernel writes the lock ledger, with the mm class's holds by call and the mean mmap hold (printed); and the
        # kernel lock's use there against the split's prediction (0.15-0.35, falsified over 0.5), printed as a named
        # miss when over it, never red
        if N > 1 and mm_tot is not None and mm_pairs:
            ok('LOCK-WAIT', f'{mm_word}: ' + '; '.join(lock_wait_sum(mm_pairs, mm_tot['wall'], hz)) +
               mm_calls(mm_pairs, hz) + ' (printed)')
            # amendment 11: the build's convoy is not the memory calls' entries' (MM-OFF-KLOCK's 0.01): printed, with the
            # prediction for the take before the change (under 1% of the window)
            en = entry_offlock(mm_pairs, mm_tot['wall'], hz)
            if en is None:
                not_asked(['MM-ENTRY-OFFLOCK'], 'no `mmspin` line (a test kernel before the entry\'s instrument)')
            else:
                ok('MM-ENTRY-OFFLOCK', f"{mm_word}: the memory calls' entries spun {100 * en['share']:.2f}% of the batches' "
                                       f"window for an mm word under the kernel lock; {en['by']} (printed: the prediction "
                                       f"under 1%: {'held' if en['share'] < 0.01 else 'NOT held'})")
        if N == 1:
            not_asked(['MM-BUILD-USE'], "one processor: the lock's use is the most jobs'")
        elif mm_tot is not None and mm_tot['cpus'] and mm_tot['wall']:
            use = sum(c['hold'] for c in mm_tot['cpus'].values()) / mm_tot['wall']
            txt = f"{mm_word}: the kernel lock held {use:.2f} of the batches' window (0.15-0.35 predicted, falsified over 0.5"
            if use > 0.5:
                missed('MM-BUILD-USE', txt + ': the prediction notes/smp-mm-lock.md made for the split, falsified; printed, '
                                             'not gated)')
            else:
                ok('MM-BUILD-USE', txt + '; printed, not gated)')
    else:
        not_asked(['MM-OFF-KLOCK', 'MM-BUILD-USE'], 'the shipped kernel has no ledger (SMP_BUILD_KERNEL=test asks it)')

    # The test build explicitly requests the strict row. A missing ledger
    # is then unread evidence, never a shipped/unrequested interpretation.
    if N == 1:
        not_asked(['MM-MIDCALL-OFFLOCK'], 'one processor: the bound is the four-processor build')
    elif not a.midcall:
        not_asked(['MM-MIDCALL-OFFLOCK'], 'strict row not requested for this build')
    else:
        mid_pairs, mid_walls = [], []
        order = [(r, at) for r, jobs, at in snap_order if jobs == 4]
        events = [(int(r), at, edge) for r, jobs, at, edge in re.findall(
            r'^BENCH KLOCK round=(\d+) jobs=(\d+) at=(before|after) (begin|end)$', text, re.M) if int(jobs) == 4]
        want = [(r, at, edge) for r in range(3) for at in ('before', 'after') for edge in ('begin', 'end')]
        valid = events == want and order == [(r, at) for r in range(3) for at in ('before', 'after')]
        for r in range(3):
            bk, ek = (r, 4, 'before'), (r, 4, 'after')
            if snap_counts.get(bk) == 1 and snap_counts.get(ek) == 1 and snaps.get(bk) and snaps.get(ek):
                mid_pairs.append((locks.get(bk), locks.get(ek)))
                mid_walls.append(klock_delta(snaps[bk], snaps[ek])['wall'])
            else:
                valid = False
        wall = sum(mid_walls) if valid and len(mid_walls) == 3 and all(w > 0 for w in mid_walls) else 0
        midcall_offlock(mid_pairs, wall, 'four jobs', 3)

elif a.kind == 'ledger':
    # px166 (stage 3): KLOCK-LEDGER, the instrument's own truth in a test kernel. The probe reads /proc/pax-klock, runs
    # a load on every processor (system calls, a pipe's writes and reads, page faults) and reads it again; the boot's
    # command line has `pax.klockhold=20` (CPU 0's tick holds the lock 20 ms once a second under the key `test`).
    # (a) closure: at each read every processor's holds closed equal its fresh acquisitions but for the reader's own
    #     open hold (exactly one processor one short), and over the window the keys' holds sum to the processors';
    # (b) exclusion: the processors' holds over the window at most its wall plus 1% (one holder at a time);
    # (c) the known hold: the window's seconds, give or take one, as `test` holds of 20 ms within 5% each (gated where
    #     the timed bounds are; under TCG the hold's length follows the emulated TSC, so it is printed), and CPU 0's
    #     longest hold at least 19 ms. That longest leaves kmain's first hold (`boot`, 70-350 ms in the boots read) out:
    #     a longest keyed `boot` is red anywhere, since it would carry the clause whatever the known hold measured.
    # KLOCK-WAIT (each processor's spin over the wall) and KLOCK-HOLDS (the keys' shares) are printed.
    why, said = [], []
    reads = {int(mm[1]): mm[2] for mm in re.finditer(r'^SMP-LEDGER read (\d+) begin\n(.*?)^SMP-LEDGER read \1 end$',
                                                       text, re.M | re.S)}
    done = 'SMP-LEDGER done' in text
    hz = tsc_hz()
    parsed = {r: klock_parse(b) for r, b in reads.items()}
    if len(reads) != 2 or not done:
        why.append(f'{len(reads)} of 2 reads of /proc/pax-klock' + ('' if done else ', no `SMP-LEDGER done`'))
    elif not all(parsed.values()):
        why.append(f'no ledger in /proc/pax-klock: {reads[0].splitlines()[:1]} (not a test kernel?)')
    else:
        for r in (0, 1):
            short = {i: c['fresh'] - c['closed'] for i, c in parsed[r]['cpus'].items()}
            off = [i for i, k in short.items() if k not in (0, 1)]
            if off or sum(short.values()) != 1:
                i = off[0] if off else min(short)
                c = parsed[r]['cpus'][i]
                why.append(f'(a) closure: read {r}: cpu {i} took {c["fresh"]} and closed {c["closed"]}; '
                           f'{sum(short.values())} holds open in all, want the reader\'s one')
        d = klock_delta(parsed[0], parsed[1])
        kh = sum(k['hold'][0] for k in d['keys'].values())
        ch = sum(c['hold'] for c in d['cpus'].values())
        kn = sum(k['hold'][1] for k in d['keys'].values())
        cn = sum(c['closed'] for c in d['cpus'].values())
        # stage 3a, unit 2: a read whose keys did not fit the page (`more N`) cannot be summed: the page is red, not
        # the closure
        left = [(r, parsed[r]['more']) for r in (0, 1) if parsed[r]['more']]
        if left:
            why.append('; '.join(f'(a) the page left out {m} keys at read {r}' for r, m in left) +
                       ': the keys\' holds cannot be summed against the processors\'')
        elif kh != ch or kn != cn:
            why.append(f'(a) closure: the keys\' holds {kh} cycles in {kn} against the processors\' {ch} in {cn}')
        use = ch / d['wall'] if d['wall'] else 0
        if use > 1.01:
            why.append(f'(b) exclusion: the processors held the lock {use:.2f} of the window, more than one holder')
        secs = d['wall'] / hz if hz else 0
        t = d['keys'].get('test', dict(hold=(0, 0)))['hold']
        lo, hi = max(int(secs) - 1, 0), int(secs) + 1
        each = t[0] / t[1] / hz * 1000 if t[1] and hz else 0
        longest = parsed[1]['cpus'].get(0, {}).get('longest', 0) / hz * 1000 if hz else 0
        hold_txt = f'the known hold {t[1]} times, {each:.1f} ms each'
        # stage 3a, unit 2: where the kernel says its own rate and the known hold's shortest, (c) gates the count and
        # the shortest within 19.0-21.0 ms at that rate (a host's stall only lengthens a hold); the longest printed
        kz = parsed[1].get('khz', 0)
        tk = parsed[1]['keys'].get('test', {})
        if left and 'test' not in parsed[1]['keys']:
            why.append('(c) the known hold\'s key left out by the page')
        elif kz and tk.get('shortest') is not None and t[1]:
            sh = tk['shortest'] / kz * 1000
            lg = (tk.get('longest') or 0) / kz * 1000
            hold_txt = (f'the known hold {t[1]} times, the shortest {sh:.1f} ms at the kernel\'s {kz / 1e9:.3f} GHz, the '
                        f'longest {lg:.1f} ms')
            if not lo <= t[1] <= hi:
                why.append(f'(c) the known hold: {t[1]} of {lo}-{hi} `test` holds counted in the {secs:.1f} s window')
            elif not 19.0 <= sh <= 21.0:
                if TIMED:
                    why.append(f'(c) the known hold: the shortest {sh:.1f} ms (want 19.0-21.0 at the kernel\'s '
                               f'{kz / 1e9:.3f} GHz), the longest {lg:.1f} ms')
                else:
                    hold_txt += f' (printed: {accel() or "no accelerator said"})'
        elif parsed[1]['cpus'].get(0, {}).get('lkey') == 'boot':
            why.append(f"(c) cpu 0's longest hold is kmain's first (`boot`, {longest:.1f} ms), which the longest must "
                       f'leave out')
        elif not lo <= t[1] <= hi:
            why.append(f'(c) the known hold: {t[1]} of {lo}-{hi} `test` holds counted in the {secs:.1f} s window')
        elif not 19.0 <= each <= 21.0 or longest < 19.0:
            if TIMED:
                why.append(f'(c) the known hold: {t[1]} of {lo}-{hi}, {each:.1f} ms each (want 19.0-21.0), cpu 0\'s '
                           f'longest {longest:.1f} ms')
            else:
                hold_txt += f' (printed: {accel() or "no accelerator said"})'
        said.append(f'(a) every hold closed but the reader\'s own; (b) the processors held the lock {use:.2f} of the '
                    f'{d["wall"] / hz * 1000:.0f} ms window; (c) {hold_txt}')
        # px166 (stage 3a, unit 1): (d) the lock ledger, where the test build has it (--lockled): at each read the
        # ranks checked and every word given back as often as taken on every processor; LOCK-WAIT printed
        if a.lockled:
            lp = {r: lock_parse(reads[r]) for r in (0, 1)}
            inflight = []
            if not all(lp.values()):
                why.append('(d) no lock ledger in /proc/pax-klock (no `lock-ranks` line)')
            else:
                for r in (0, 1):
                    if not lp[r]['checked']:
                        why.append(f'(d) /proc/pax-klock says `lock-ranks off` at read {r}')
                    for (word, i), c in sorted(lp[r]['words'].items()):
                        # stage 3a, unit 2: shoot, frames and the mm class are taken off the kernel lock too, so a read
                        # can find one held on a processor: one more taken than given, said
                        if word in OFF_LOCK_WORDS and c['took'] == c['gave'] + 1:
                            inflight.append(f'at read {r} {word} held off the kernel lock on cpu {i}')
                        elif c['took'] != c['gave']:
                            why.append(f'(d) a word not given back: read {r}: {word} cpu {i} took {c["took"]} and '
                                       f'gave {c["gave"]}')
                    for word, c in sorted(lp[r]['all'].items()):  # stage 3a, unit 2: each word's sum
                        held_off = word in OFF_LOCK_WORDS and 0 < c['took'] - c['gave'] <= N
                        if c['took'] != c['gave'] and not held_off and not any(k[0] == word for k in lp[r]['words']):
                            why.append(f'(d) a word not given back: read {r}: {word} took {c["took"]} and gave '
                                       f'{c["gave"]}')
                nw = len({w for w, _ in lp[1]['words']} | set(lp[1]['all']))
                ncpu = len({i for _, i in lp[1]['words']}) or N
                sums = '; the sums: the per-processor lines left out by the page' if lp[1].get('cpus_out') else ''
                said[-1] += (f'; (d) every word given back as often as taken ({nw} word{"" if nw == 1 else "s"}, '
                             f'{ncpu} processor{"" if ncpu == 1 else "s"}{sums})' + ''.join(f'; {x}' for x in inflight))
                ok('LOCK-WAIT', '; '.join(lock_wait(lp[0], lp[1], d['wall'], hz)) + ' (printed)')
        ok('KLOCK-WAIT', f"spin over the window's wall by processor {klock_wait(d)}%{klock_longwait(d, hz)} (printed)")
        ok('KLOCK-HOLDS', '; '.join(klock_holds(d, hz)) + ' (printed)')
        ok('SHOOT-EXPOSURE', 'the window: ' + shoot_exposure(parsed[1], hz) + ' (printed)')  # amendment 2
        # stage 3a, unit 2: munmap's share of the kernel lock's hold cycles over the window (0.78-0.86 before the
        # split), predicted under 0.05 once it runs off the lock and read at 0.09-0.10: printed as a named miss. The
        # claim on what the split changes: munmap's hold a call (MM-MUNMAP-HOLD) and the lock's use (MM-KLOCK-USE)
        mm_off_klock(d, ('sys:11',), 'munmap (sys:11)', " over the window", "at the window's end", miss=True)
        mm_munmap_hold(d, hz)
        if d['cpus']:
            mm_klock_use(use, d['wall'] / hz * 1000 if hz else 0)
        else:
            not_asked(['MM-KLOCK-USE'], 'no cpu lines (one processor): the lock\'s use is not said')
    bad = bad_lines()
    if bad:
        why.append(f'the kernel said: {bad[:3]}')
    if why:
        fail('KLOCK-LEDGER', '; '.join(why[:4]), why[4:])
    else:
        ok('KLOCK-LEDGER', said[0])
    held_ledger(parsed if len(reads) == 2 and done else {}, dict(held_reads()), hz, ledger_pairs())
elif a.kind == 'rank':
    # px166 (stage 3a, unit 1): LOCK-RANK, the rank check's own truth. The test build given `pax.smpdebug pax.rankflip`:
    # a second after CPU 0's ticks begin its tick takes console and then net, out of order, once (both free under the
    # kernel lock, so it cannot hang); the next fresh take of the kernel lock names it and panics
    why = []
    if SMPDEBUG_LINE not in text:
        why.append(f'no `{SMPDEBUG_LINE}` line')
    if 'testwords: pax.rankflip (a test kernel)' not in text:
        why.append('no `testwords: pax.rankflip (a test kernel)` line')
    named = re.findall(r'^testwords: LOCK-RANK (.*)$', text, re.M)
    want = 'cpu 0 took net (rank 15) holding console (rank 20)'
    if not named:
        why.append('no LOCK-RANK line: the flip was not caught')
    elif named != [want]:
        why.append(f'the LOCK-RANK line names {named[:2]}, want {want}')
    elif not re.search(r'^PANIC lock rank: ', text[text.find('testwords: LOCK-RANK '):], re.M):
        why.append('no `PANIC lock rank: ` after it')
    bad = [b for b in bad_lines() if not b.startswith('PANIC lock rank: ')]
    if bad:
        why.append(f'the kernel said: {bad[:3]}')
    if why:
        fail('LOCK-RANK', '; '.join(why[:4]), why[4:])
    else:
        ok('LOCK-RANK', f'`pax.rankflip` named: {want}, then the panic')
elif a.kind == 'build-cost':
    # px166 (stage 3): the shipped stub calls' cost. The build image booted with the head's shipped kernel and with
    # trunk's in turn, three boots each at four processors (tests/mpx6-smp's SMP_BUILD_AGAINST); the serial is a list,
    # `head LOG` / `trunk LOG`, each LOG's host times beside it (LOG.times). Per kernel, the least of its boots' one-job
    # and four-job walls (each boot's own least of three); the noise, each kernel's spread over its boots (the largest
    # over the least, less one), the larger of the two; whether the head is slower than trunk by more than that noise.
    # Printed, never gated: the falsifier is read, not enforced.
    why = []
    base = pathlib.Path(a.serial).parent
    walls = {'head': [], 'trunk': []}
    for ln in text.splitlines():
        m = re.fullmatch(r'(head|trunk) (\S+)', ln.strip())
        if not m:
            continue
        tp = base / f'{m[2]}.times'
        tm = json.loads(tp.read_text()) if tp.exists() else []
        one = [t for _r, j, t in tm if j == 1]
        four = [t for _r, j, t in tm if j == 4]
        if len(one) != 3 or len(four) != 3:
            why.append(f'{m[2]}: no batch figures ({len(one)} of one job, {len(four)} of four)')
            continue
        walls[m[1]].append((min(one), min(four)))
    if not why and (len(walls['head']) != 3 or len(walls['trunk']) != 3):
        why.append(f'{len(walls["head"])} head and {len(walls["trunk"])} trunk boots, want 3 of each')
    if why:
        fail('SMP-BUILD-COST', '; '.join(why[:3]), why[3:])
    else:
        best = {w: (min(x[0] for x in v), min(x[1] for x in v)) for w, v in walls.items()}
        spread = {w: (max(x[0] for x in v) / min(x[0] for x in v) - 1, max(x[1] for x in v) / min(x[1] for x in v) - 1)
                  for w, v in walls.items()}
        noise = (max(spread['head'][0], spread['trunk'][0]), max(spread['head'][1], spread['trunk'][1]))
        slow = (best['head'][0] / best['trunk'][0] - 1, best['head'][1] / best['trunk'][1] - 1)
        verdict = ('within the noise' if slow[0] <= noise[0] and slow[1] <= noise[1] else
                   f'OUTSIDE the noise: the head slower by {100 * slow[0]:.0f}% at one job, {100 * slow[1]:.0f}% at four')
        ok('SMP-BUILD-COST', f'one job head {best["head"][0] * 1000:.0f} ms trunk {best["trunk"][0] * 1000:.0f} ms, four jobs '
                             f'head {best["head"][1] * 1000:.0f} ms trunk {best["trunk"][1] * 1000:.0f} ms (each the least of '
                             f'three boots); noise one job {100 * noise[0]:.0f}%, four jobs {100 * noise[1]:.0f}% (the larger '
                             f'spread); {verdict} (printed)')

elif a.kind == 'memory':
    # stage 3a, unit 2: the memory calls, several processors at once. Each row's lines as the probe writes them
    # (tests/mpx6-smp.d/probe.c's `memory` mode); the kernel lock's ledger read around the churn and the convoy.
    hz = tsc_hz()
    kreads = {int(mm[1]): mm[2] for mm in re.finditer(r'^SMP-MEM klock (\d+) begin\n(.*?)^SMP-MEM klock \1 end$',
                                                       text, re.M | re.S)}
    # MEM-FRAMES-EXACT
    why = []
    b4 = re.search(r'^SMP-MEM churn before free-kb (\d+)$', text, re.M)
    af = re.search(r'^SMP-MEM churn after free-kb (\d+) settle-ms (\d+) left (\d+)$', text, re.M)
    hd = re.search(r'^SMP-MEM churn processes (\d+) threads (\d+) ms (\d+)$', text, re.M)
    # pax#572: each churner thread's slowest call, where the probe names it: the call, its pages, its microseconds, the
    # APIC ID it ran on before and after
    ch = [dict(pid=int(m[1]), tid=int(m[2]), ops=int(m[3]), corrupt=int(m[4]), failed=int(m[5]),
               slow=(m[6], int(m[7]), int(m[8]), m[9], m[10]) if m[6] else None) for m in
          re.finditer(r'^SMP-MEM churner pid (\d+) tid (\d+) ops (\d+) mmap \d+ munmap \d+ mprotect \d+ brk \d+ '
                      r'corrupt (\d+) failed (\d+)(?: slowest (\w+) pages (\d+) us (\d+) apic (\d+) (\d+))?$', text, re.M)]
    if not (b4 and af and hd):
        why.append('the churn\'s lines missing: ' + ', '.join(n for n, m in (('before', b4), ('after', af),
                                                                             ('processes', hd)) if not m))
    else:
        bk, ak = int(b4[1]), int(af[1])
        if ak != bk:
            why.append(f'free memory after the churn {ak} kB, before it {bk} kB: {abs(ak - bk)} kB '
                       f'{"lost" if ak < bk else "gained"}')
        if int(af[3]):
            why.append(f'{af[3]} processors still ran a churner after the settle')
        if len(ch) != int(hd[2]) or not ch:
            why.append(f'{len(ch)} of {hd[2]} churner lines')
        # the churn's window runs from one release, made once every churner thread has set up (the probe's ready line,
        # one): a release before that lets a thread spend its window on setup, read as a churner that made no call
        rd_ = re.findall(r'^SMP-MEM churn ready (\d+) of (\d+) waited-ms (\d+)$', text, re.M)
        if len(rd_) != 1:
            why.append(f'{len(rd_)} `churn ready` lines, want 1: the release was not shown after every churner\'s setup')
        elif int(rd_[0][0]) != int(rd_[0][1]) or int(rd_[0][1]) != int(hd[2]):
            why.append(f'released before every churner was ready: {rd_[0][0]} of {rd_[0][1]} '
                       f'({hd[2]} churner threads)')
    for c in ch:
        if c['corrupt']:
            why.append(f'a churner found another\'s stamp in its pages: pid {c["pid"]} tid {c["tid"]} corrupt {c["corrupt"]}')
        if c['failed']:
            why.append(f'a churner\'s calls failed: pid {c["pid"]} tid {c["tid"]} failed {c["failed"]}')
        if not c['ops']:
            why.append(f'a churner made no call: pid {c["pid"]} tid {c["tid"]}')
    # stage 3a, unit 2 (§7): the frames audit (/proc/pax-frames, the test build's), read halfway through the churn
    aud = re.search(r'^SMP-MEM audit begin\n(.*?)^SMP-MEM audit end$', text, re.M | re.S)
    am = re.search(r'^frames-audit spaces (\d+) leaves (\d+) unmarked (\d+) doubled (\d+) outside (\d+) exempt (\d+)$',
                   aud[1], re.M) if aud else None
    if not aud:
        why.append('no frames audit (`SMP-MEM audit`)')
    elif not am:
        why.append(f'the audit: {(aud[1].strip().splitlines() or ["(empty)"])[0][:120]}')
    else:
        if int(am[3]):
            why.append(f'the audit: {am[3]} leaves map a frame kernel/frames holds free')
        if int(am[4]):
            why.append(f'the audit: {am[4]} frames in two leaves')
        if int(am[5]):
            why.append(f'the audit: {am[5]} leaves map a frame outside kernel/frames\' span')
        if not int(am[2]):
            why.append('the audit: no user leaf in any space (read when no churner ran)')
    if why:
        fail('MEM-FRAMES-EXACT', '; '.join(why[:4]), why[4:])
    else:
        sl = max((c for c in ch if c['slow']), key=lambda c: c['slow'][2], default=None)
        slow = ''
        if sl:
            op, pg, us, a0, a1 = sl['slow']
            slow = (f'; the slowest call: {op} of {pg} pages, {us / 1000:.1f} ms (pid {sl["pid"]} tid {sl["tid"]}), on apic '
                    f'{a0} before it and apic {a1} after')
        ok('MEM-FRAMES-EXACT', f'free memory {b4[1]} kB before the churn and after it (settled in {af[2]} ms); '
                               f'{len(ch)} threads of {hd[1]} processes, {sum(c["ops"] for c in ch)} calls, no stamp of '
                               f'another found; the audit halfway: {am[2]} leaves in {am[1]} spaces, every frame marked '
                               f'used, none in two leaves ({am[6]} a file\'s or copy-on-write){slow}; '
                               f'released together once all {rd_[0][0]} were set up ({rd_[0][2]} ms)')
    # MEM-BRK-ONE
    why = []
    bb = re.search(r'^SMP-MEM brk before free-kb (\d+)$', text, re.M)
    br = re.search(r'^SMP-MEM brk rounds (\d+) base (\S+) final (\S+) pages (\d+) below-ok (\d+) above-faulted (\w+)$',
                   text, re.M)
    ba_ = re.search(r'^SMP-MEM brk after free-kb (\d+) settle-ms (\d+) left (\d+)$', text, re.M)
    if not (bb and br and ba_):
        why.append('the brk race\'s lines missing')
    else:
        if br[5] != br[4]:
            why.append(f'{br[5]} of the {br[4]} pages under the final break read and written')
        if br[6] != 'yes':
            why.append('the page above the final break did not fault')
        if ba_[1] != bb[1]:
            why.append(f'free memory after the race {ba_[1]} kB, before it {bb[1]} kB')
        if int(ba_[3]):
            why.append(f'{ba_[3]} processors still ran the racing process after the settle')
    if why:
        fail('MEM-BRK-ONE', '; '.join(why))
    else:
        ok('MEM-BRK-ONE', f'two threads, {br[1]} moves of the break each: the final break {br[3]}, all {br[4]} pages under '
                          f'it read and written, the page above it faulted; free memory {bb[1]} kB before and after')
    # STACK-SMP-ONCE (px203)
    why = []
    so = re.search(r'^SMP-MEM stackonce threads (\d+) pages (\d+) marks (\d+) of (\d+) free-drop-kb (-?\d+) '
                   r'promise-drop-kb (-?\d+)$', text, re.M)
    if not so:
        why.append('no `SMP-MEM stackonce` line')
    else:
        th, pg, mk, of, fd, pd = (int(x) for x in so.groups())
        if th < 2 or pg != 64 or of != th * pg:
            why.append(f'{th} threads over {pg} pages, {of} marks owed (two threads at least, over 64 pages)')
        if mk != of:
            why.append(f'{mk} of the {of} marks in the stack pages (a page backed twice loses one)')
        if fd != 4 * pg:
            why.append(f'MemFree fell {fd} kB, {4 * pg} wanted (a frame a page)')
        if pd != 4 * pg:
            why.append(f'the promise fell {pd} kB, {4 * pg} wanted')
    if why:
        fail('STACK-SMP-ONCE', '; '.join(why))
    else:
        ok('STACK-SMP-ONCE', f'{th} threads released at once over {pg} untouched stack pages: all {of} marks in place; '
                             f'MemFree and the promise {fd} kB down each')
    # MEM-TLB
    why = []
    tl = re.search(r'^SMP-MEM tlb rounds (\d+) faulted (\d+) stale (\d+) timeout (\d+) apart (\d+)$', text, re.M)
    if not tl:
        why.append('no `SMP-MEM tlb` line')
    else:
        r_, f_, s_, t_ = (int(tl[i]) for i in (1, 2, 3, 4))
        if r_ != 64:
            why.append(f'{r_} of 64 rounds')
        if s_:
            why.append(f'{s_} of {r_} rounds read the page after its mapping change returned')
        if t_:
            why.append(f'{t_} rounds neither faulted nor read in 5 s')
        if f_ + s_ + t_ != r_:
            why.append(f'{f_} faulted, {s_} stale and {t_} timed out of {r_} rounds')
    ranges = re.findall(r'^SMP-MEM tlb-ranges pages 1 32 33 256 257 1024 unmaps ([0-9 ]+) protects ([0-9 ]+)$', text, re.M)
    if len(ranges) != 1 or [list(map(int, v.split())) for v in ranges[0]] != [[6, 6, 6, 6, 5, 5], [5, 5, 5, 5, 5, 5]]:
        why.append('range coverage missing or wrong: last pages of 1,32,33,256,257,1024 pages, unmapped and protected')
    if why:
        fail('MEM-TLB', '; '.join(why))
    else:
        ok('MEM-TLB', f'{tl[1]} rounds, each reader\'s load after the mapping change faulted; reader and unmapper seen on two '
                      f'processors in {tl[5]}')
    # Stage 3a, unit 2: the plants' forcing words on this boot's command line (the test words say each). A green head
    # must be green with them on; their gaps set the churn's waits and the convoy's time, so where they are on those are
    # printed without the head's prediction, which the boots without them judge clause by clause
    FORCING = re.findall(r'^testwords: (pax\.(?:framesgap|brkgap|shootslow|entrygap)=\d+) \(a test kernel\)', text, re.M)
    FORCED_NOTE = (f" (printed: the boot carries the plants' forcing words ({', '.join(FORCING)}); the head's prediction is "
                   f"judged in the boots without them)")
    # MEM-CONVOY (printed)
    cv = re.search(r'^SMP-MEM convoy mmap-us (\d+) mmap-ret (\S+) brk-us (\d+) brk-late-us (\d+) a-cpu (\S+) b-cpu (\S+)$',
                   text, re.M)
    if not cv:
        fail('MEM-CONVOY', 'no `SMP-MEM convoy` line')
    elif cv[2] != 'ok':
        fail('MEM-CONVOY', f'the 64 MiB mmap failed: {cv[2]}')
    else:
        mu, bu, late = int(cv[1]), int(cv[3]), int(cv[4])
        kl = klock_parse(kreads.get(3, '')) if 3 in kreads else None
        lw, lwus = '', None
        if kl and hz:
            lws = [(c['longwait'], i) for i, c in kl['cpus'].items() if c.get('longwait') is not None]
            if lws:
                w, i = max(lws)
                where = "in the convoy's window" if kl.get('window') else 'since the boot'  # pax#572: since-read
                lw = f'; the longest kernel lock wait {where} {w / hz * 1000:.2f} ms (cpu {i}{who(kl["cpus"][i])})'
                lwus = w / hz * 1e6
        ratio = bu / mu if mu else 0
        # §13 (b)'s three clauses: the mmap 15-60 ms at 2; the sibling's wait and the longest kernel lock wait each
        # 0.5-1.5 times the mmap's time
        if FORCING:
            verdict = FORCED_NOTE
        else:
            parts = [f'the mmap 15-60 ms at 2: {"held" if 15000 <= mu <= 60000 else "NOT held"}' if N == 2 else
                     "the mmap's time is predicted at 2 alone",
                     f'the sibling\'s wait 0.5-1.5 of it: {"held" if 0.5 <= ratio <= 1.5 else "NOT held"} ({ratio:.2f})']
            if lwus is not None and mu:
                lr = lwus / mu
                # amendment 11: at 2 no third processor waits in the convoy, so the clause is printed there, not judged
                parts.append(f'the longest kernel lock wait over it {lr:.2f}, printed, not judged at 2 (no third processor '
                             f'to wait in a convoy)' if N == 2 else
                             f'the longest kernel lock wait 0.5-1.5 of it: {"held" if 0.5 <= lr <= 1.5 else "NOT held"} '
                             f'({lr:.2f})')
            verdict = ' (printed: the head\'s prediction: ' + '; '.join(parts) + ')'
        ok('MEM-CONVOY', f'the eager 64 MiB mmap took {mu / 1000:.1f} ms; its sibling\'s brk, {late / 1000:.1f} ms after it '
                         f'began, waited {bu / 1000:.1f} ms ({ratio:.2f} of it){lw}; a-cpu {cv[5]} b-cpu {cv[6]}{verdict}')
    # MEM-END
    why = []
    if 'SMP-END asking reboot(2) halt' not in text:
        why.append('no `SMP-END asking reboot(2) halt`')
    want = STOP_LINE.format(n=N - 1)
    if N > 1 and want not in text:
        why.append(f'no `{want}`')
    bad = bad_lines(ending=True)
    if bad:
        why.append(f'the kernel said: {bad[:3]}')
    if why:
        fail('MEM-END', '; '.join(why[:4]), why[4:])
    else:
        ok('MEM-END', f'the end asked while another process unmapped: {N - 1} application processors stopped, no bad line')
    # MEM-VFORK (§4's case for kind 5): a vfork child's brk under its parent's word while a sibling churns
    vf = re.search(r'^SMP-MEM vfork rounds (\d+) ok (\d+) bad (\d+) churn-ops (\d+)$', text, re.M)
    if not vf:
        fail('MEM-VFORK', 'no `SMP-MEM vfork` line')
    else:
        vr, vk, vb, vo = (int(x) for x in vf.groups())
        if vk != vr or vb:
            fail('MEM-VFORK', f'{vk} of {vr} vfork rounds read back their pages ({vb} bad)')
        elif vo == 0:
            fail('MEM-VFORK', 'the parent\'s other thread made no call while the child ran: not forced')
        else:
            ok('MEM-VFORK', f'a vfork child moved the break {vr} times (16 pages each, written and read back) while its '
                            f'parent\'s other thread made {vo} calls')
    # Amendment 12: the guards of the entry's wait off the kernel lock. The wait watches the holder's processor, never
    # the area, which a sibling's exec moves (`move_area`) and a reap frees. Each step's counts from its reads of
    # /proc/pax-klock (`mmoff ... refused R moved M`); `pax.entrygap` (the memory image) widens the window, and where it
    # is on the window must have been hit; in memplain the counts are printed
    gap = re.search(r'^testwords: pax\.entrygap=(\d+) \(a test kernel\)', text, re.M)
    unforced = ' (printed: the boot has no `pax.entrygap`, so the window is not forced)'
    # Stage 3a.3's split exec: the exec gives its space's word back before it builds and takes it again only to
    # publish, in the same kernel-lock hold, so a waiter can be ended in place inside a wait off the lock only while it
    # waits on a third thread's word: the holder, the waiter and the exec on three processors at once. At 2 that never
    # happens (a KVM take read refused 0 of 546 waits there, 6 refused at 16), so the count is printed at 2 with the
    # reason, under KVM and TCG alike, and judged at 4 and 16.
    exec_judged = N > 2
    exec_at_two = (' (printed at 2, not judged: the exec gives its space\'s word back before it builds and takes it again '
                   'only to publish, in the same kernel lock hold, so at two processors no waiter can be inside a wait off '
                   'the lock when the exec ends it; judged at 4 and 16)')
    # MEM-VFORK-WAIT's the same way: the holder and the vfork child fill both processors, so whether the group's end (a
    # sibling's exit_group, or in odd rounds the holder's own straight after a grow) lands inside the child's wait off
    # the lock is the scheduler's interleaving under TCG (a hosted boot read moved 0 at 2); under KVM it is hit every
    # time (32 of 32 forced boots at 2, moved 3). A child that does not finish, a failed call, a panic or a fault is red at
    # 2 under either.
    vfork_judged = N > 2 or KVM
    vfork_at_two = (' (the window printed at 2 under TCG, not judged: two processors hold the holder and the vfork child, so '
                    'whether the group\'s end lands inside the child\'s wait off the lock is the scheduler\'s interleaving '
                    'there; judged at 16, and at 2 under KVM)')

    def guard_counts(b, e):
        if b not in kreads or e not in kreads:
            return None, f'no `SMP-MEM klock {b if b not in kreads else e}` read'
        lb, le = lock_parse(kreads[b]), lock_parse(kreads[e])
        ob, oe = (lb or {}).get('mmoff'), (le or {}).get('mmoff')
        if not ob or not oe or ob['refused'] is None or oe['refused'] is None:
            return None, 'no `refused R moved M` in the `mmoff` line of the step\'s reads'
        return {k: oe[k] - ob[k] for k in ('waits', 'refused', 'moved')}, ''

    def panic_before(line_re):
        # a PANIC before the step's line, or with no line at all: the boot ended inside the step
        m = re.search(line_re, text, re.M)
        cut = m.start() if m else len(text)
        return [x[0] for x in BAD.finditer(text[:cut]) if x[0].startswith('PANIC')]
    # MEM-VFORK-WAIT: a vfork child's calls through its parent's group's end (the space passes to it, `own_borrowed`)
    # `started`: how many children began (each round's group ends only after its child's start, a bounded wait), so a
    # round whose child never existed is named apart from a child that began and did not finish
    # `of at most`: the bound to which the probe goes on while no round has hit the window (its GUARD_MOST)
    vre = r'^SMP-MEM vforkwait rounds (\d+) of at most (\d+) done (\d+)(?: started (\d+))? calls (\d+) bad (\d+)$'
    least, most = 6, 24
    vw = re.search(vre, text, re.M)
    pan = panic_before(vre)
    why = []
    if pan:
        why.append(f'the kernel panicked: {pan[0]}')
    elif not vw:
        why.append('no `SMP-MEM vforkwait` line')
    else:
        vr, vm, vd, vc, vb = (int(vw.group(i)) for i in (1, 2, 3, 5, 6))
        vs = None if vw.group(4) is None else int(vw.group(4))
        gc, gwhy = guard_counts(4, 5)
        if vd != vr:
            why.append(f'{vd} of {vr} vfork children finished' + (
                '' if vs is None else f' ({vs} started)' if vs == vr else
                f' ({vs} started: a round\'s group ended before its child existed)'))
        if vb:
            why.append(f'{vb} of the children\'s {vc} calls failed')
        if gc is None:
            why.append(gwhy)
        elif vm != most:
            why.append(f'the probe goes on to at most {vm} rounds, the judge asks for {most}')
        elif not least <= vr <= most:
            why.append(f'{vr} rounds, not the {least} to {most} asked for')
        elif gap and gc['moved'] == 0 and vr < most and not why:
            why.append(f'the probe stopped after {vr} of {most} rounds with the window not hit (moved 0, {gc["waits"]} waits)')
        elif gap and vfork_judged and gc['moved'] == 0 and not why:
            why.append(f'not forced in {vr} rounds: no vfork child\'s wait off the lock ended at its own word (moved 0, '
                       f'{gc["waits"]} waits)')
    if why:
        fail('MEM-VFORK-WAIT', '; '.join(why[:4]), why[4:])
    else:
        ok('MEM-VFORK-WAIT', f'{vr} rounds: each vfork child made its calls through its parent\'s group\'s end ({vc} calls, '
                             f'none failed); off the lock {gc["waits"]} waits, {gc["moved"]} ended at the child\'s own word'
                             + (' (the first six rounds missed the window)' if vr > least and gc['moved'] else '')
                             + (unforced if not gap else '' if vfork_judged else vfork_at_two))
    # MEM-EXEC-WAIT: a sibling's exec ending a waiter in place and moving the area under it; the waiter refused once it
    # takes the kernel lock again (EINTR), no read of the old area after its unmap (a kernel fault)
    ere = r'^SMP-MEM execwait rounds (\d+) exec-ok (\d+) calls (\d+)$'
    ew = re.search(ere, text, re.M)
    pan = panic_before(ere)
    why = []
    if pan:
        why.append(f'the kernel panicked: {pan[0]}')
    elif not ew:
        why.append('no `SMP-MEM execwait` line')
    else:
        er, ek, ec = (int(x) for x in ew.groups())
        gc, gwhy = guard_counts(5, 6)
        kids = len(re.findall(r'^SMP-MEM execwait child pid \d+$', text, re.M))
        if ek != er or kids != er:
            why.append(f'{ek} of {er} execs ran (status 9), {kids} child lines')
        elif er < least:
            why.append(f'only {er} rounds, at least {least} required')
        if gc is None:
            why.append(gwhy)
        elif gc['refused'] < 0 or gc['waits'] < gc['refused']:
            why.append(f'invalid off-lock counts: {gc["refused"]} refusals in {gc["waits"]} waits')
        # Check how long the probe looked and why it stopped. Each additional
        # round names its start, not its end: the last child must be reaped.
        window = re.findall(r'^SMP-MEM execwait window-ms (\d+) elapsed-ms (\d+) first-six (-?\d+) bad (\d+)$', text, re.M)
        retries = [(int(r), int(ms), int(count)) for r, ms, count in re.findall(
            r'^SMP-MEM execwait retry (\d+) start-ms (\d+) refused (-?\d+)$', text, re.M)]
        if len(window) != 1:
            why.append('missing or duplicate window line')
        else:
            bound, elapsed, first, bad = map(int, window[0])
            if bad:
                why.append(f'{bad} failed waiter call(s)')
            if bound != 15000:
                why.append(f'window is {bound} ms, want 15000 ms')
            if not (gap and exec_judged) and (er > least or elapsed):
                why.append('unexpected retry where the window is only printed')
            if len(retries) != max(0, er - least) or any(r != i for i, (r, _, _) in enumerate(retries, least + 1)):
                why.append(f'retry receipts do not cover rounds {least + 1} through {er}')
            starts = [ms for _, ms, _ in retries]
            counts = [first] + [count for _, _, count in retries]
            if starts != sorted(starts) or (starts and (starts[-1] >= bound or starts[-1] > elapsed)):
                why.append('retry start outside the window or out of order')
            if min(counts) < 0:
                if not why:  # an aborted first round has no sixth sample
                    why.append('refusal count unreadable or regressed')
            elif any(counts[:-1]):
                why.append('continued after a refusal')
            elif gc and counts[-1] != gc['refused']:
                why.append(f'last sample has {counts[-1]} refusals, ledger has {gc["refused"]}')
            if not why and gap and exec_judged and gc['refused'] == 0:
                if elapsed < bound:
                    why.append(f'stopped before the {bound} ms window ended ({elapsed} ms, {er} rounds)')
                else:
                    why.append(f'not forced in {bound} ms after six rounds: no waiter was ended in place while it waited '
                               f'off the lock (refused 0, {gc["waits"]} waits), {er} rounds, {elapsed} ms of retries')
    if why:
        fail('MEM-EXEC-WAIT', '; '.join(why[:4]), why[4:])
    else:
        ok('MEM-EXEC-WAIT', f'{er} rounds: each sibling\'s exec ran (the child\'s line, status 9) while its siblings called '
                            f'({ec} calls); off the lock {gc["waits"]} waits, {gc["refused"]} refused after a wait (ended in '
                            f'place by the exec), no fault'
                            + (f' (first six missed, hit in round {er} after {elapsed} ms)' if er > least else '')
                            + (unforced if not gap else '' if exec_judged else exec_at_two))
    # MEM-RESTART (stage 3a.3): the shared pre-effect retry, kernel/sched's `mm_restart`, for a regular file's read, a
    # stat, an open and a directory's listing, each waiting off the kernel lock behind a sibling's brk while the group
    # ends (even rounds) or a sibling execs (odd rounds). The test build's witness, since the boot: at each retake after
    # a wait a caller whose identity no longer holds (`refused`: the retry's next check refuses it in that hold, before
    # any effect), and at each try after a wait one made with an identity that no longer held (`stale`: that check
    # skipped). The check after each wait refuses a lost identity before any try, so in a correct kernel no try after a
    # wait is made with one: a stale try is the skipped check's signature whether or not the try then refuses the caller
    # (kernel/sched's try refuses one ended in place by itself, so counting only the words taken would miss it). A stale
    # try anywhere in the boot is red, as is any duplicated or lost effect the probe reads back. The
    # window, forced by `pax.entrygap` under the step's own arm, needs the group's end or the exec on a third processor
    # while the holder holds and the caller waits: judged at 4 and 16, printed at 2 with that reason.
    # At four processors require the initial end/exec pair, then stop at the first round boundary with a refusal.
    restart_judged = N > 2
    restart_timed = bool(gap) and restart_judged
    restart_cap = 24
    first = 0
    cap_ok = False
    restart_at_two = (' (printed at 2, not judged: the group\'s end and the sibling\'s exec each need a third processor '
                      'while the holder holds the word and the caller waits off the lock; judged at 4 and 16)')
    rre = (r'^SMP-MEM restart rounds (\d+) ended (\d+) execs (\d+) bytes (\d+) read-bad (\d+) stats (\d+) stat-bad (\d+) '
           r'opens (\d+) open-bad (\d+) lists (\d+) list-bad (\d+)$')
    rw = re.search(rre, text, re.M)
    pan = panic_before(rre)
    why = []
    rc = None
    stale = [p['mmrestart']['stale'] for p in (lock_parse(b) for b in kreads.values()) if p and p.get('mmrestart')]
    if stale and max(stale) > 0:
        why.append(f'{max(stale)} tries after a wait made with an identity that no longer held (the retry\'s check after '
                   f'its wait skipped)')
    if pan:
        why.append(f'the kernel panicked: {pan[0]}')
    elif not rw:
        why.append('no `SMP-MEM restart` line')
    else:
        rr, re_, rx, rb, rbad, rs, rsbad, ro, robad, rl, rlbad = (int(x) for x in rw.groups())
        kids = len(re.findall(r'^SMP-MEM restart child pid \d+$', text, re.M))
        if restart_timed:
            if rr < (2 if N == 4 else 6):
                why.append(f'{rr} rounds, at least {2 if N == 4 else 6} required')
        elif N == 4:
            caps = re.findall(r'^SMP-MEM restart retry cap (\d+)$', text, re.M)
            if len(caps) != 1:
                why.append('no one `SMP-MEM restart retry cap` line')
            elif int(caps[0]) != restart_cap:
                why.append(f'retry cap {caps[0]}, want exactly {restart_cap}')
            else:
                cap_ok = True
            if not 2 <= rr <= restart_cap:
                why.append(f'{rr} rounds, want 2 to {restart_cap}')
        elif rr != 6:
            why.append(f'{rr} rounds, want exactly 6')
        if re_ != rr - rr // 2 or rx != rr // 2:
            why.append(f'{re_} of {rr - rr // 2} groups ended (status 5), {rx} of {rr // 2} execs ran (status 9)')
        if kids != rx:
            why.append(f'{kids} child lines for {rx} execs')
        for count, bad, what, wrong in ((rb, rbad, 'byte read', 'rounds\' file reads not each delivered once, in order'),
                                        (rs, rsbad, 'stat made', 'stats failed or differed'),
                                        (ro, robad, 'open made', 'opens failed or returned another descriptor'),
                                        (rl, rlbad, 'listing made', 'listings failed or differed')):
            if bad:
                why.append(f'{bad} {wrong}')
            if not count:
                why.append(f'no {what}')
        lb, le = (lock_parse(kreads[k]) if k in kreads else None for k in (9, 10))
        if not lb or not le or not lb.get('mmrestart') or not le.get('mmrestart'):
            why.append('no `mmrestart` line in the step\'s reads of /proc/pax-klock (klock 9 and 10)')
        else:
            rc = {k: le['mmrestart'][k] - lb['mmrestart'][k] for k in ('waits', 'refused')}
            window = re.findall(r'^SMP-MEM restart window-ms (\d+) elapsed-ms (\d+) first-six (-?\d+) bad (\d+)$',
                                text, re.M)
            receipts = re.findall(r'^SMP-MEM restart retry (\d+)(?: start-ms (\d+))? refused (-?\d+)$', text, re.M)
            samples = [(int(r), int(v)) for r, _, v in receipts]
            starts = [(int(r), int(ms)) for r, ms, _ in receipts if ms]
            if not restart_timed and (window or starts):
                why.append('unexpected retry window where the window is only printed')
            if restart_timed:
                # How long the probe looked and why it stopped: each later round names its start, not its end
                if [r for r, _ in samples] != list(range(1, rr + 1)):
                    why.append(f'retry receipts do not cover rounds 1 through {rr}')
                elif len(window) != 1:
                    why.append('missing or duplicate window line')
                else:
                    bound, elapsed, first_six, bad = map(int, window[0])
                    counts = [v for _, v in samples]
                    first = next((r for r, v in samples if v > 0), 0)
                    stop = max(2 if N == 4 else 6, first)
                    if bad:
                        why.append(f'{bad} failed call(s), lost round(s) or stale tries said by the probe')
                    if bound != 15000:
                        why.append(f'window is {bound} ms, want 15000 ms')
                    if [r for r, _ in starts] != list(range(7, rr + 1)):
                        why.append(f'retry starts do not cover rounds 7 through {rr}')
                    ms = [t for _, t in starts]
                    if ms != sorted(ms) or (ms and (ms[-1] >= bound or ms[-1] > elapsed)):
                        why.append('retry start outside the window or out of order')
                    if rr <= 6 and elapsed:
                        why.append('retry time reported without a retry')
                    if min(counts) < 0:
                        why.append('could not read the retry refusal counter at a round boundary')
                    elif counts != sorted(counts):
                        why.append('retry refusal count decreased')
                    elif counts[-1] != rc['refused']:
                        why.append(f'last retry receipt has {counts[-1]} refusals, ledger has {rc["refused"]}')
                    elif first_six != counts[min(6, rr) - 1]:
                        why.append(f'first-six says {first_six} refusals, the receipts say {counts[min(6, rr) - 1]}')
                    elif first and rr != stop:
                        why.append(f'first refusal in round {first}, stopped after {rr} rounds, want {stop}')
                    if not why and not first and elapsed < bound:
                        why.append(f'stopped before the {bound} ms window ended ({elapsed} ms, {rr} rounds)')
                    elif not why and not first:
                        why.append(f'not forced in {bound} ms after six rounds: no caller of the shared retry was ended '
                                   f'while it waited off the lock (refused 0, {rc["waits"]} waits), {rr} rounds, '
                                   f'{elapsed} ms of retries')
            elif N == 4 and cap_ok and 2 <= rr <= restart_cap:
                if [r for r, _ in samples] != list(range(1, rr + 1)):
                    why.append(f'retry receipts do not cover rounds 1 through {rr}')
                else:
                    counts = [v for _, v in samples]
                    first = next((r for r, v in samples if v > 0), 0)
                    if min(counts) < 0:
                        why.append('could not read the retry refusal counter at a round boundary')
                    elif counts != sorted(counts):
                        why.append('retry refusal count decreased')
                    elif counts[-1] != rc['refused']:
                        why.append(f'last retry receipt has {counts[-1]} refusals, ledger has {rc["refused"]}')
                    if first and rr != max(2, first):
                        why.append(f'first refusal in round {first}, stopped after {rr} rounds, want {max(2, first)}')
                    elif not first and rr != restart_cap:
                        why.append(f'stopped at {rr} rounds without a refusal, want {restart_cap}')
    if why:
        fail('MEM-RESTART', '; '.join(why[:4]), why[4:])
    else:
        ok('MEM-RESTART', f'{rr} rounds ({re_} groups ended, {rx} execs): a file read a byte at a time ({rb} bytes, each '
                          f'delivered once, in order), {rs} stats, {ro} opens (one descriptor number) and {rl} listings '
                          f'(each the same), none failed; the shared retry waited {rc["waits"]} times off the lock, '
                          f'{rc["refused"]} callers refused after a wait, no try after a wait with a stale identity'
                          + (f' (first six missed, hit in round {rr} after {elapsed} ms)' if restart_timed and rr > 6 else
                             f'; first refusal in round {first}' if restart_timed and N == 4 else
                             f'; first refusal in round {first} of at most {restart_cap}' if N == 4 and first else '')
                          + (unforced if not gap else '' if restart_judged else restart_at_two))
    # MEM-PTY-RUNS (#589's pty runs): kernel/console moves a pty's bytes to and from user memory in runs, one take of the
    # space's mm word a run (MM-CENSUS (d) keeps it so). The probe's cases at each run boundary, each `ok` or WRONG with
    # what it found; a missing case, a panic before the count, or any case not ok is red. No timing: 2 and 16 alike.
    PTY_CASES = ('wrap-oq', 'wrap-iq', 'wrap-ring', 'split-read', 'split-write', 'zero', 'onlcr-edge', 'onlcr-room',
                 'isig-mid')
    pre = r'^SMP-MEM ptyrun cases (\d+) ok (\d+)$'
    pc = re.search(pre, text, re.M)
    pan = panic_before(pre)
    got = dict(re.findall(r'^SMP-MEM ptyrun ([\w-]+) (ok|WRONG .*)$', text, re.M))
    why = []
    if pan:
        why.append(f'the kernel panicked: {pan[0]}')
    elif not pc:
        why.append('no `SMP-MEM ptyrun cases` line')
    else:
        why += [f'no `SMP-MEM ptyrun {c}` line' for c in PTY_CASES if c not in got]
        why += [f'{c}: {got[c][len("WRONG "):]}' for c in PTY_CASES if c in got and got[c] != 'ok']
    if why:
        fail('MEM-PTY-RUNS', '; '.join(why[:4]), why[4:])
    else:
        ok('MEM-PTY-RUNS', f'{len(PTY_CASES)} cases, each ok: a ring\'s runs across its frames\' edges and its end (OQ, IQ, '
                           f'the slave\'s ring), a buffer with a PROT_NONE page refused whole (-EFAULT, nothing moved, '
                           f'read and write), a zero-length call, ONLCR at a run\'s first and last byte and at the last '
                           f'byte of room, a ^C in the middle of a master\'s write')
    # MEM-SHOOT-BUSY (amendment 2): a shootdown that reaches a sibling inside a long kernel-lock call waits past 1 s
    # while that sibling holds the lock, says so and goes on; the head before the fix panics at 1 s
    why = []
    if not re.search(r'^testwords: pax\.slowcall=(\d+) \(a test kernel\)', text, re.M):
        why.append('no `testwords: pax.slowcall=MS (a test kernel)` line: the word was not taken (a shipped kernel?)')
    bz = re.search(r'^SMP-MEM busy pages (\d+) munmap-us (\d+) munmap-ret (\S+) slow-us (\d+) a-cpu (\S+) b-cpu (\S+)$',
                   text, re.M)
    waits = re.findall(r'^tlb: a shootdown waited (\d+) cycles for cpu (\d+), busy under the kernel lock$', text, re.M)
    # a panic before the case's line ended the boot inside it (the head before the fix); one after it is the end's
    # (MEM-END's)
    pan = [b for b in bad_lines(ending=True) if b.startswith('PANIC')]
    if not bz:
        why.append(f'the kernel panicked: {pan[0]}' if pan else 'no `SMP-MEM busy` line')
    elif bz[3] != 'ok':
        why.append(f'B\'s munmap failed: {bz[3]}')
    else:
        us, slow, ac, bc = int(bz[2]), int(bz[4]), bz[5], bz[6]
        mine = [int(c) for c, cpu in waits if cpu == ac]
        bound_txt = f'{SHOOT_BOUND} cycles, {SHOOT_BOUND / hz * 1000:.1f} ms here' if hz else f'{SHOOT_BOUND} cycles'
        if ac == bc or ac == '-' or bc == '-':
            why.append(f'not forced: A and B both on cpu {ac}' if ac == bc else f'not forced: a-cpu {ac} b-cpu {bc}')
        # kernel/tlb's bound is TSC cycles (TSC_BOUND, 1 s at 4 GHz): the case forces it only where A's call and B's
        # munmap both pass that many cycles at this host's rate
        elif slow * hz < SHOOT_BOUND * 1000000:
            why.append(f'not forced: A\'s call held {slow / 1000:.1f} ms, under the shootdown\'s bound ({bound_txt})')
        elif us * hz < SHOOT_BOUND * 1000000:
            why.append(f'not forced: B\'s munmap took {us / 1000:.1f} ms, under the shootdown\'s bound ({bound_txt})')
        elif not mine:
            why.append(f'no `tlb: a shootdown waited ... busy under the kernel lock` line for cpu {ac}')
    if why:
        fail('MEM-SHOOT-BUSY', '; '.join(why[:4]), why[4:])
    else:
        wt = f'{max(mine) / hz * 1000:.1f} ms' if hz else f'{max(mine)} cycles'
        ok('MEM-SHOOT-BUSY', f'B\'s munmap of {bz[1]} pages returned after {us / 1000:.1f} ms while A (cpu {ac}) was '
                             f'{slow / 1000:.1f} ms in a kernel-lock call; the kernel waited {wt} for cpu {ac}, busy under '
                             f'the kernel lock, and did not panic')
    # One present range, a real remote target, and a bounded number of completed requests.
    why = []
    batches = list(re.finditer(r'^SMP-MEM batch pages (\d+) munmap-us (\d+) munmap-ret (\S+) a-cpu (\S+) b-cpu (\S+)$',
                               text, re.M))
    reads = list(re.finditer(r'^SMP-MEM klock ([78]) begin\n(.*?)^SMP-MEM klock \1 end$', text, re.M | re.S))
    starts = re.findall(r'^SMP-MEM klock [78] begin$', text, re.M)
    ends = re.findall(r'^SMP-MEM klock [78] end$', text, re.M)
    if len(batches) != 1:
        why.append('want exactly one `SMP-MEM batch` line')
    elif (len(reads) != 2 or len(starts) != 2 or len(ends) != 2 or [r[1] for r in reads] != ['7', '8']
          or reads[0].end() >= reads[1].start() or reads[1].end() >= batches[0].start()):
        why.append('want exactly one ordered pair of klock reads 7 and 8 before the batch result')
    else:
        bm = batches[0]
        pages = int(bm[1])
        cpus = (bm[4], bm[5])
        if pages != BATCH_PAGES:
            why.append(f'{pages} pages, want {BATCH_PAGES}')
        if bm[3] != 'ok':
            why.append(f'the munmap failed: {bm[3]}')
        if not all(c.isdecimal() and 0 <= int(c) < N for c in cpus) or cpus[0] == cpus[1]:
            why.append(f'not forced: the sibling and caller must be on distinct processors in [0, {N}): {cpus}')
        parsed = [lock_parse(r[2]) for r in reads]
        sums = [(lock_sums(r) or {}).get('shoot') if r else None for r in parsed]
        if not all(sums):
            why.append('no shoot word counts in klock reads 7 and 8')
        else:
            asked = sums[1]['took'] - sums[0]['took']
            gave = sums[1]['gave'] - sums[0]['gave']
            if asked < 0 or gave < 0:
                why.append('the shoot counters moved backwards')
            elif asked == 0:
                why.append(f'not forced: {pages} pages unmapped asked no shootdown request')
            elif gave != asked:
                why.append(f'the shoot request/release deltas differ: {asked}/{gave}')
            elif asked > BATCH_LIMIT:
                why.append(f'{pages} pages unmapped asked {asked} shootdown requests (at most {BATCH_LIMIT})')
    if why:
        fail('MEM-SHOOT-BATCH', '; '.join(why))
    else:
        ok('MEM-SHOOT-BATCH', f'{pages} pages unmapped in {int(bm[2]) / 1000:.1f} ms asked {asked} shootdown requests '
                              f'(at most {BATCH_LIMIT}), the sibling on cpu {bm[4]}')
    # SHOOT-EXPOSURE (amendment 2, printed): over the churn's window and the convoy's
    segs = []
    for name, (r0, r1) in (('the churn', (0, 1)), ('the convoy', (2, 3))):
        if r0 in kreads and r1 in kreads and klock_parse(kreads[r1]):
            segs.append(f'{name}: ' + shoot_exposure(klock_parse(kreads[r1]), hz, lead=not segs))
    if segs:
        ok('SHOOT-EXPOSURE', '; '.join(segs) + ' (printed)')
    else:
        fail('SHOOT-EXPOSURE', 'no read of /proc/pax-klock around the churn or the convoy')
    # LOCK-WAIT and KLOCK-WAIT over the churn, printed, the longest single waits against the head's prediction
    bound = 5.0 if N <= 2 else 50.0
    p0, p1 = (klock_parse(kreads[r]) if r in kreads else None for r in (0, 1))
    if p0 and p1:
        d = klock_delta(p0, p1)
        lws = [(c['longwait'], i) for i, c in p1['cpus'].items() if c.get('longwait') is not None]
        txt = f"the churn: spin over the window's wall by processor {klock_wait(d)}%"
        if lws and hz:
            w, i = max(lws)
            ms = w / hz * 1000
            txt += (f'; longest single wait {"in the window" if p1.get("window") else "since the boot"} {ms:.2f} ms '
                    f'(cpu {i}{who(p1["cpus"][i])})')
            if not FORCING:
                txt += f', {"within" if ms <= bound + 1 else "past"} the prediction for the head ({bound + 1:.0f} ms at {N})'
        ok('KLOCK-WAIT', txt + (FORCED_NOTE if FORCING else ' (printed)'))
        ok('KLOCK-HOLDS', 'the churn: ' + '; '.join(klock_holds(d, hz)) + ' (printed)')  # pax#572
        if a.lockled:
            l0, l1 = lock_parse(kreads[0]), lock_parse(kreads[1])
            if l0 and l1:
                txt = 'the churn: ' + '; '.join(lock_wait(l0, l1, d['wall'], hz))
                mm = lock_sums(l1).get('mm')
                if mm is None:
                    txt += '; no mm word (the kernel lock serializes the calls)'
                elif hz:
                    ms = mm['longwait'] / hz * 1000
                    txt += f'; the longest single mm wait {ms:.2f} ms (cpu {mm["lwcpu"]}{who(mm)})'
                    if not FORCING:
                        txt += f', {"within" if ms <= bound else "past"} the prediction for the head ({bound:.0f} ms at {N})'
                ok('LOCK-WAIT', txt + (FORCED_NOTE if FORCING else ' (printed)'))
                # amendment 11: the memory calls' entries no longer wait for their word under the kernel lock
                en = entry_offlock([(l0, l1)], d['wall'], hz)
                if en is None:
                    fail('MM-ENTRY-OFFLOCK', 'no `mmspin` line in /proc/pax-klock around the churn')
                else:
                    txt = (f"the memory calls' entries spun {100 * en['share']:.2f}% of the window for an mm word under the "
                           f"kernel lock (under 1%); {en['off']}; {en['by']}")
                    (fail if en['share'] >= 0.01 else ok)('MM-ENTRY-OFFLOCK', txt)
                # amendment 13: the round each entry was served at, the waiter reserving the word's next entry
                er = entry_rounds([(l0, l1)])
                if er is None:
                    fail('MM-ENTRY-ROUNDS', 'no `served` counts on the `mmoff` line around the churn')
                else:
                    sv, fb = er['served'], er['fallbacks']
                    waited = sv[1] + sv[2] + sv[3] + fb
                    tail = sv[3] + fb
                    pct = 100 * tail / waited if waited else 0.0
                    counts = (f"the entries served at round 1, 2, 3, 4: {sv[0]}, {sv[1]}, {sv[2]}, {sv[3]}, {fb} fallbacks")
                    rest = (f"{er['lost']} tries after a wait not served, {er['deferred']} deferrals to a reservation, "
                            f"{er['healed']} stale reservations healed")
                    if not waited:
                        txt = f'the churn: no entry waited off the lock; {counts}; {rest}'
                    else:
                        txt = (f'the churn: {counts}; of the {waited} that waited {tail} reached round 4 ({pct:.2f}%, '
                               f'under 1%{"" if pct < 1 else ": NOT held"}); {rest}')
                    why = []
                    if waited and pct >= 1:
                        why.append(f'{tail} of the {waited} entries that waited reached round 4 ({pct:.2f}%, 1% or more)')
                    if N == 2 and fb:
                        why.append(f'{fb} fallbacks at 2 (none predicted)')
                    if FORCING:
                        ok('MM-ENTRY-ROUNDS', txt + FORCED_NOTE)
                    elif why:
                        fail('MM-ENTRY-ROUNDS', '; '.join(why) + f'; {counts}; {rest}')
                    else:
                        ok('MM-ENTRY-ROUNDS', txt)
            else:
                fail('LOCK-WAIT', 'no lock ledger in /proc/pax-klock around the churn (no `lock-ranks` line)')
    else:
        fail('KLOCK-WAIT', f'{len(kreads)} reads of /proc/pax-klock, want the churn\'s two (0 and 1)')

    if N == 1:
        not_asked(['MM-MIDCALL-OFFLOCK'], 'one processor: the memory share is not asked')
    elif not a.lockled:
        not_asked(['MM-MIDCALL-OFFLOCK'], 'instrumented memory row not requested')
    else:
        p0, p1 = (klock_parse(kreads.get(r, '')) for r in (0, 1))
        begin = re.findall(r'^SMP-MEM klock ([01]) begin$', text, re.M)
        end = re.findall(r'^SMP-MEM klock ([01]) end$', text, re.M)
        valid = begin == ['0', '1'] and end == ['0', '1']
        pairs = [(lock_parse(kreads.get(0, '')), lock_parse(kreads.get(1, '')))] if p0 and p1 and valid else []
        wall = klock_delta(p0, p1)['wall'] if pairs else 0
        midcall_offlock(pairs, wall, 'the churn', 1, bool(FORCING))

    # pax#850 (MM-SPIN-UNDER-KLOCK): the copy convoy's window (reads 11 and 12): thread A's memory calls hold its space's
    # mm word off the kernel lock while the main thread B copies to and from its own memory (clock_gettime, gettimeofday,
    # a pipe's write and read, poll, a pty master's ioctl(FIONREAD), a zero nanosleep). Every mm take is made under the
    # kernel lock, so the mm class's contended takes over the window (`lockall mm … contended`) are waits for a busy
    # word with the kernel lock held. Red on any; red when the case was not forced (A mapped under 4 times, a kind of
    # copy never made, A and B never seen on two processors); not asked at 1. The window's mm spin by class (`mmspin`)
    # and, from the fix, the gate's waits off the lock (`mmgate waits`) are printed.
    row = 'MM-SPIN-UNDER-KLOCK'
    ccre = (r'^SMP-MEM copyconvoy maps (\d+) clock (\d+) tod (\d+) pipe (\d+) poll (\d+) ioctl (\d+) sleep (\d+) '
            r'a-cpu (\S+) (\S+) b-cpu (\S+) (\S+)$')
    cc = re.search(ccre, text, re.M)
    pan = panic_before(ccre)
    if N == 1:
        not_asked([row], 'one processor: no sibling runs beside the copies')
    elif not a.lockled:
        not_asked([row], 'the mm class\'s contended count is the test build\'s ledger')
    elif pan:
        fail(row, f'the kernel panicked: {pan[0]}')
    elif not cc:
        fail(row, 'no `SMP-MEM copyconvoy` line')
    else:
        lb, le = (lock_parse(kreads[k]) if k in kreads else None for k in (11, 12))
        mb, me = (lock_sums(x).get('mm') if x else None for x in (lb, le))
        if not (lb and le):
            fail(row, 'no lock ledger read around the copy convoy (`SMP-MEM klock 11` and `12`, each with `lock-ranks`)')
        elif me is None:
            fail(row, 'no `lockall mm` line at the copy convoy\'s second read')
        else:
            cont = me['cont'] - (mb['cont'] if mb else 0)
            took = me['took'] - (mb['took'] if mb else 0)
            spin = ''
            sb, se = lb.get('mmspin'), le.get('mmspin')
            if sb and se:
                spin = '; the mm spin under the lock by class: ' + ', '.join(f'{k} {se[k] - sb[k]}' for k in se)
            gb, ge = (re.search(r'^mmgate waits (\d+)', x, re.M) for x in (kreads[11], kreads[12]))
            gate = f'; the gate\'s waits off the lock {int(ge[1]) - int(gb[1])}' if gb and ge else ''
            maps = int(cc[1])
            kinds = dict(zip(('clock_gettime', 'gettimeofday', 'pipe', 'poll', 'ioctl', 'nanosleep'),
                             (int(cc[i]) for i in range(2, 8))))
            looks = [tuple(int(v) if v.isdigit() else None for v in (cc[8 + i], cc[10 + i])) for i in (0, 1)]
            apart = [x for x in looks if x[0] is not None and x[1] is not None and x[0] != x[1]]
            calls = ', '.join(f'{k} {v}' for k, v in kinds.items())
            txt = (f'{cont} of {took} mm takes over the window found the word busy (each a wait with the kernel lock '
                   f'held); A mapped 32 MiB {maps} times; B\'s calls: {calls}; A and B at the two looks '
                   f'{cc[8]}/{cc[10]} and {cc[9]}/{cc[11]}{spin}{gate}')
            why = []
            if cont > 0:
                why.append(f'{cont} waits for a busy mm word with the kernel lock held, 0 wanted')
            if maps < 4:
                why.append(f'not forced: A mapped {maps} times, 4 at least wanted')
            for k, v in kinds.items():
                if not v:
                    why.append(f'not forced: no {k} made')
            if not apart:
                why.append('not forced: A and B never seen on two processors')
            if why:
                fail(row, '; '.join(why) + f' ({txt})')
            else:
                ok(row, txt)

    # pax#851 (KLOCK-OVERTAKES): a getppid thread a processor for 2 s; the test build counts, at each fresh acquisition
    # of the kernel lock, the acquisitions others made since that entry's first look (`klock-overtakes max M passed P
    # passed-max Q takes T overs O`, since the ledger's pages): a fair lock lets each other processor pass one waiting
    # entry at most once, so M is N - 1 at most (entries a fair lock passed over, their processor gone past the
    # hand-off's bound, are counted apart, P and Q, and printed). Every such entry follows a pass-over of its turn
    # (kernel/klock's OVERS, O), so P over O is entries claimed out of their turn. Judged at 16 (15 hammering beside any
    # one entry); printed at 2 and 4. Red: M over N - 1; P over O (where the kernel writes O); not forced (no call made,
    # or under N / 2 threads seen running halfway); a missing line.
    row = 'KLOCK-OVERTAKES'
    otre = r'^SMP-MEM overtakes threads (\d+) calls (\d+) running (\d+)$'
    ovre = r'^klock-overtakes max (\d+) passed (\d+) passed-max (\d+) takes (\d+)(?: overs (\d+))?$'
    ot = re.search(otre, text, re.M)
    pan = panic_before(otre)
    if N == 1:
        not_asked([row], 'one processor: no entry waits beside another')
    elif not a.lockled:
        not_asked([row], 'the overtakes are the test build\'s ledger')
    elif pan:
        fail(row, f'the kernel panicked: {pan[0]}')
    elif not ot:
        fail(row, 'no `SMP-MEM overtakes` line')
    else:
        ov = re.search(ovre, kreads.get(14, ''), re.M)
        if not ov:
            fail(row, 'no `klock-overtakes` line in the read after the step (`SMP-MEM klock 14`)')
        else:
            mx, ps, pmx, takes = (int(x) for x in ov.groups()[:4])
            overs = int(ov[5]) if ov[5] is not None else None
            threads, calls, running = (int(x) for x in ot.groups())
            bound = N - 1
            txt = (f'the most acquisitions others made while one entry waited for the kernel lock: {mx} (since the boot; '
                   f'a fair lock\'s bound at {N} is {bound}); {ps} entries passed over (their most {pmx}); {takes} '
                   f'fresh acquisitions; {threads} getppid threads made {calls} calls, {running} seen running halfway'
                   + (f'; {overs} turns passed over' if overs is not None else ''))
            why = []
            if mx > bound:
                why.append(f'{mx} acquisitions passed one waiting entry, {bound} at most')
            if overs is not None and ps > overs:
                # every entry a fair lock passes over follows a pass-over of its turn; more of them than pass-overs are
                # entries that claimed out of their turn
                why.append(f'{ps} entries passed over but {overs} turns passed over: entries claimed out of their turn')
            if not calls:
                why.append('not forced: no getppid call made')
            elif running < max(2, N // 2):
                why.append(f'not forced: {running} of {threads} threads seen running, {max(2, N // 2)} at least wanted')
            if N < 16:
                ok(row, txt + (f' ({"; ".join(why)}; ' if why else ' (') + 'printed: judged at 16)')
            elif why:
                fail(row, '; '.join(why) + f' ({txt})')
            else:
                ok(row, txt)

    # The kernel lock's wait counters (/proc/pax-cpus' ` klock-wait C klock-free F klock-waits K` on each processor's
    # line, TSC cycles and entries since the boot). KLOCK-WAIT-COUNT: A's slow call holds the lock `pax.slowcall` ms (D
    # cycles, A's own reading) while B calls getpid back to back on another processor, so B's processor waits about as
    # long: between D - 20 ms (its first look after A took the lock) and D + 20 ms + D / 50 (the window's other waits),
    # one more entry that waited at least, and D / 100 cycles at most of it free (the lock was held, never free). The
    # words and the count are judged in every boot; the cycles where the timed bounds are (KVM, the processors fitting
    # the host). Red: a word missing, a bound passed; not forced (A and B not seen apart throughout, a call under 1 s,
    # no getpid made).
    def apart(m):
        return tuple(int(x) if x.isdigit() else None for x in (m[3], m[4], m[5], m[6]))

    def seen_apart(a0, a1, b0, b1):
        return a0 is not None and a0 == a1 and b0 is not None and b0 == b1 and a0 != b0

    row = 'KLOCK-WAIT-COUNT'
    kwre = r'^SMP-MEM klockwait slow-cycles (\d+) hz (\d+) a-cpu (\S+) (\S+) b-cpu (\S+) (\S+) calls (\d+)$'
    kw = re.search(kwre, text, re.M)
    pan = panic_before(kwre)
    if N == 1:
        not_asked([row], 'one processor: no entry waits beside another')
    elif pan:
        fail(row, f'the kernel panicked: {pan[0]}')
    elif not kw:
        fail(row, 'no `SMP-MEM klockwait` line')
    elif not proc('klockwait-1') or not proc('klockwait-2'):
        fail(row, 'no /proc/pax-cpus read around the slow call (`klockwait-1`, `klockwait-2`)')
    else:
        (w1, m1), (w2, m2) = klock_words('klockwait-1'), klock_words('klockwait-2')
        d, hz, calls = int(kw[1]), int(kw[2]), int(kw[7])
        a0, a1, b0, b1 = apart(kw)
        ms = max(hz // 1000, 1)
        why = []
        if m1 or m2:
            why.append(f'no klock-wait words on the lines of processors {sorted(set(m1) | set(m2))}')
        if not seen_apart(a0, a1, b0, b1):
            why.append(f'not forced: A on {a0}/{a1} and B on {b0}/{b1}, not seen on two processors throughout')
        if d < 1000 * ms:
            why.append(f'not forced: the slow call took {d // ms} ms, no `pax.slowcall` held it 1 s')
        if not calls:
            why.append('not forced: B made no getpid call')
        if not why and (b0 not in w1 or b0 not in w2):
            why.append(f'processor {b0} has no counters')
        if why:
            fail(row, '; '.join(why))
        else:
            dw, df, dk = (w2[b0][k] - w1[b0][k] for k in range(3))
            lo, hi = d - 20 * ms, d + 20 * ms + d // 50
            txt = (f'B\'s processor {b0} waited {dw} cycles ({dw // ms} ms) over A\'s {d}-cycle ({d // ms} ms) slow call on '
                   f'processor {a0}, {dk} entries that waited, {df} cycles of it free; the window {lo} to {hi}')
            hard = [x for x, bad in (('B\'s processor counted no entry that waited', dk < 1),
                                    ('more cycles free than waited', df > dw)) if bad]
            timed = [x for x, bad in ((f'waited {dw} cycles, outside {lo} to {hi}', not lo <= dw <= hi),
                                     (f'{df} cycles free while the lock was held, {d // 100} at most', df > d // 100)) if bad]
            if hard or (TIMED and timed):
                fail(row, '; '.join(hard + timed) + f' ({txt})')
            else:
                ok(row, txt + (f' ({"; ".join(timed)}; {UNTIMED})' if timed else f' ({UNTIMED})' if not TIMED else ''))

    # KLOCK-FREE-COUNT: 20 rounds in which the test kernel (`pax.turnstall=S`) stalls the waiter holding the next turn
    # S cycles inside its spin as A's slow call gives the lock back, and A's own getpid at once finds the lock free on
    # that turn: A's processor counts it free until the waiter comes back or A passes the turn over at the kernel's
    # bound P (`klock passovers … pass-cycles P`), so about min(S, P) a round. Over the rounds sent: between half that
    # and that plus 5 us a round; never more free than waited. Judged at 2 (the only waiters are B and A) where the
    # timed bounds are; printed at 4 and 16 (other processors' ticks queue too); the words always.
    def stall_rounds():
        """The rounds' readings, or (None, why)."""
        kfre = r'^SMP-MEM klockfree rounds (\d+) hz (\d+) a-cpu (\S+) (\S+) b-cpu (\S+) (\S+) calls (\d+)$'
        tsre = r'^turnstall cycles (\d+) sent (\d+) none (\d+) late (\d+)$'
        kf = re.search(kfre, text, re.M)
        pan = panic_before(kfre)
        if pan:
            return None, f'the kernel panicked: {pan[0]}'
        if not kf:
            return None, 'no `SMP-MEM klockfree` line'
        p1, p2 = proc('klockfree-1'), proc('klockfree-2')
        if not p1 or not p2:
            return None, 'no /proc/pax-cpus read around the rounds (`klockfree-1`, `klockfree-2`)'
        t1, t2 = (re.search(tsre, kreads.get(k, ''), re.M) for k in (15, 16))
        if not t2:
            return None, 'no `turnstall` line in the read after the rounds (`SMP-MEM klock 16`): no `pax.turnstall` acted'
        (w1, m1), (w2, m2) = klock_words('klockfree-1'), klock_words('klockfree-2')
        a0, a1, b0, b1 = apart(kf)
        r = dict(rounds=int(kf[1]), hz=int(kf[2]), a=a0, b=b0, calls=int(kf[7]), stall=int(t2[1]),
                 sent=int(t2[2]) - (int(t1[2]) if t1 else 0), none=int(t2[3]) - (int(t1[3]) if t1 else 0),
                 late=int(t2[4]) - (int(t1[4]) if t1 else 0), pc=p2['passcycles'],
                 overs=None if p1['passovers'] is None or p2['passovers'] is None else p2['passovers'] - p1['passovers'])
        why = []
        if m1 or m2:
            why.append(f'no klock-wait words on the lines of processors {sorted(set(m1) | set(m2))}')
        if r['pc'] is None:
            why.append('no `klock passovers N pass-cycles P` line')
        if not seen_apart(a0, a1, b0, b1):
            why.append(f'not forced: A on {a0}/{a1} and B on {b0}/{b1}, not seen on two processors throughout')
        if r['sent'] < r['rounds'] // 2:
            why.append(f'not forced: {r["sent"]} of {r["rounds"]} rounds stalled a waiter ({r["none"]} with none on the '
                       f'next turn, {r["late"]} late)')
        if not why and (a0 not in w1 or a0 not in w2):
            why.append(f'processor {a0} has no counters')
        if why:
            return None, '; '.join(why)
        r['dw'], r['df'] = w2[a0][0] - w1[a0][0], w2[a0][1] - w1[a0][1]
        r['us5'] = 5 * r['hz'] // 1000000
        r['each'] = min(r['stall'], r['pc'])
        return r, ''

    row = 'KLOCK-FREE-COUNT'
    if N == 1:
        not_asked([row], 'one processor: no turn stands free for another')
    else:
        sr, why = stall_rounds()
        if not sr:
            fail(row, why)
        else:
            lo, hi = sr['sent'] * sr['each'] // 2, sr['sent'] * (sr['each'] + sr['us5'])
            txt = (f'{sr["sent"]} rounds held the next turn\'s waiter {sr["stall"]} cycles ({sr["none"]} with none on it, '
                   f'{sr["late"]} late); A\'s processor {sr["a"]} found the lock free {sr["df"]} cycles over them '
                   f'({sr["df"] // max(sr["sent"], 1)} a round; the bound {sr["pc"]}: {sr["each"]} a round expected, the '
                   f'window {lo} to {hi}), waited {sr["dw"]}; {sr["overs"]} turns passed over')
            hard = ['more cycles free than waited'] if sr['df'] > sr['dw'] else []
            timed = [] if lo <= sr['df'] <= hi else [f'free {sr["df"]} cycles, outside {lo} to {hi}']
            if hard or (N == 2 and TIMED and timed):
                fail(row, '; '.join(hard + timed) + f' ({txt})')
            elif N != 2:
                ok(row, txt + f' (printed: judged at 2{"; " + "; ".join(timed) if timed else ""})')
            else:
                ok(row, txt + (f' ({"; ".join(timed)}; {UNTIMED})' if timed else f' ({UNTIMED})' if not TIMED else ''))

# WAKE-ALIAS, WAKE-SPACES, WAKE-COW, WAKE-REUSE and FUTEX-COUNT beside the one-processor kinds' probe, when it printed them (the
# futexoff kind asks them always)
if a.kind in ('one', 'nosmp', 'cap1', 'detail') and re.search(r'^SMP-F(KEY|COUNT) ', text, re.M):
    futex_rows()
# MEM-NO-RETAKE and MEM-SAME: memory calls on one processor (memcall-runtime.py), when the probe printed them
if a.kind in ('one', 'nosmp', 'cap1', 'detail') and re.search(r'^SMP-MEM(CALL|SAME) ', text, re.M):
    module_rows('memcall-runtime.py')

# KLOCK-WAIT-ZERO (`one`: -smp 1; `nosmp`: one processor started): with one processor no entry finds the kernel lock
# held or its turn not come, so every read of /proc/pax-cpus says 0 for each wait counter of each processor's line and
# no turn passed over. Red: a word or the `klock passovers` line missing, any of them above 0.
if a.kind in ('one', 'nosmp', 'detail'):
    row = 'KLOCK-WAIT-ZERO'
    reads = [(m[1], proc(m[1])) for m in re.finditer(r'^SMP-PROC (\S+) begin$', text, re.M)]
    reads = [(k, p) for k, p in reads if p is not None]
    why = []
    for k, p in reads:
        got, miss = klock_words(k)
        if miss:
            why.append(f'`{k}`: no klock-wait words on processors {miss}')
        nz = [f'cpu {i} klock-wait {v[0]} klock-free {v[1]} klock-waits {v[2]}' for i, v in sorted(got.items()) if any(v)]
        if nz:
            why.append(f'`{k}`: ' + ', '.join(nz))
        if p['passovers'] is None:
            why.append(f'`{k}`: no `klock passovers` line')
        elif p['passovers']:
            why.append(f'`{k}`: {p["passovers"]} turns passed over')
    if not reads:
        fail(row, 'no /proc/pax-cpus read')
    elif why:
        fail(row, '; '.join(why))
    else:
        ok(row, f'every wait counter 0 and no turn passed over in each of {len(reads)} reads of /proc/pax-cpus')

# KLOCK-WAIT-SAMPLE (every kind whose /proc/pax-cpus reads carry the wait counters): each read says `klock wait-every
# E`, each processor's line `klock-timed T`, and T is exactly ceil(klock-waits / E): kernel/klock times a processor's
# first waited entry and then one in E, counting every waited entry, both under the lock the reader holds. Silent on a
# kernel before the wait counters (no klock-wait word anywhere).
wreads = [(m[1], proc(m[1]), locks(m[1])) for m in re.finditer(r'^SMP-PROC (\S+) begin$', text, re.M)]
wreads = [(k, p, w) for k, p, w in wreads if p is not None and any('klock-wait' in c for c in w.values())]
if wreads:
    row = 'KLOCK-WAIT-SAMPLE'
    why = []
    for k, p, ws in wreads:
        e = p['wevery']
        if e is None or e < 1:
            why.append(f'`{k}`: no `klock wait-every` line')
            continue
        for i, w in sorted(ws.items()):
            if 'klock-wait' not in w:
                continue
            if 'klock-timed' not in w:
                why.append(f'`{k}`: cpu {i} has no klock-timed word')
            elif w['klock-timed'] != -(-w['klock-waits'] // e):
                why.append(f"`{k}` (every {e}): cpu {i} timed {w['klock-timed']} of {w['klock-waits']} waits "
                           f"(want {-(-w['klock-waits'] // e)})")
    if why:
        fail(row, '; '.join(why[:3]), why[3:])
    else:
        last, lw = wreads[-1][1], wreads[-1][2]
        ok(row, f"{len(wreads)} read{'s' if len(wreads) != 1 else ''}, every {last['wevery']}: each processor's timed "
                f"waits ceil(waits / every) ({sum(c.get('klock-waits', 0) for c in lw.values())} "
                f"waits at `{wreads[-1][0]}`)")

# KLOCK-HELD-SAMPLE (every kind whose probe read /proc/pax-held): each read present and whole, and on each
# processor its timed takes exactly ceil(takes / every): kernel/klock's countdown times a processor's first take and
# then one in `every`, both counted under the lock the reader holds. Silent where the probe read none.
hreads = held_reads()
if hreads:
    row = 'KLOCK-HELD-SAMPLE'
    why = []
    for k, h in hreads:
        if isinstance(h, str):
            why.append(f'`{k}`: {h}')
            continue
        off = [f"cpu {i} timed {c['timed']} of {c['takes']} takes (want {-(-c['takes'] // h['every'])})"
               for i, c in sorted(h['cpus'].items()) if h['every'] < 1 or c['timed'] != -(-c['takes'] // h['every'])]
        if off:
            why.append(f"`{k}` (every {h['every']}): " + ', '.join(off))
        tt = sum(c['takes'] for c in h['cpus'].values())
        if tt != sum(h['takes'].values()) or sum(c['timed'] for c in h['cpus'].values()) != h['timed']:
            why.append(f"`{k}`: the processors' takes {tt} and timed against the totals' "
                       f"{sum(h['takes'].values())} and {h['timed']}")
    if why:
        fail(row, '; '.join(why[:3]), why[3:])
    else:
        last = [h for _, h in hreads][-1]
        ok(row, f"{len(hreads)} read{'s' if len(hreads) != 1 else ''}, every {last['every']}: each processor's timed "
                f"takes ceil(takes / every) ({sum(c['takes'] for c in last['cpus'].values())} takes and "
                f"{last['timed']} timed at `{hreads[-1][0]}`)")

# KLOCK-HELD-CALLS and KLOCK-HELD-HIST (every kind whose probe read /proc/pax-calls) and KLOCK-HELD-INNER (the held
# reads beside them): the header's docs. Silent where the probe read no /proc/pax-calls.
creads = calls_reads()
if creads and a.kind != 'detail':
    # KLOCK-DETAIL-OFF: every other kind boots a kernel built without the detail (tools/build-kernel --klock-detail
    # alone builds it): no /proc/pax-calls and none of its lines in /proc/pax-held.
    leak = [f'`{k}`: /proc/pax-calls read' for k, c in creads if not (isinstance(c, str) and 'missing' in c)]
    leak += [f'`{k}`: a `{w}` line in /proc/pax-held' for k, h in held_reads() if isinstance(h, dict)
             for w in ('walks', 'segments', 'reads', 'ret') if h.get(w) is not None]
    if leak:
        fail('KLOCK-DETAIL-OFF', '; '.join(leak[:3]), leak[3:])
    else:
        ok('KLOCK-DETAIL-OFF', f'{len(creads)} reads: no /proc/pax-calls and no detail line (a kernel built without it)')
if creads and a.kind == 'detail':
    why, hwhy = [], []
    for k, c in creads:
        if isinstance(c, str):
            why.append(f'`{k}`: {c}')
            hwhy.append(f'`{k}`: {c}')
            continue
        sums = dict.fromkeys(CALL_CLASSES, 0)
        for nr, e in c['calls'].items():
            sums[held_class(f'sys:{nr}')] += e['takes']
        off = [f"{cl} {sums[cl]} (the header's {c['takes'][cl]})" for cl in CALL_CLASSES
               if (sums[cl] > c['takes'][cl] if cl == 'other' else sums[cl] != c['takes'][cl])]
        if off:
            why.append(f"`{k}`: the calls' takes by class " + ', '.join(off))
        over = [f"call {nr} path {e['path']} + copy {e['copy']} over its cycles {e['cycles']}"
                for nr, e in sorted(c['calls'].items()) if e['path'] + e['copy'] > e['cycles']]
        if over:
            why.append(f'`{k}`: ' + ', '.join(over[:3]))
        tot = sum(sum(h['buckets'].values()) for h in c['hist'].values())
        if not c['timed'] - c['ncpus'] <= tot <= c['timed']:
            hwhy.append(f"`{k}`: {tot} holds binned for {c['timed']} timed takes on {c['ncpus']} processors")
        for cl, h in sorted(c['hist'].items()):
            top = max([b for b, n in h['buckets'].items() if n], default=None)
            if cl not in HELD_CLASSES or any(b < 8 or b > 39 for b in h['buckets']):
                hwhy.append(f'`{k}`: a histogram line for {cl} with buckets {sorted(h["buckets"])}')
            elif top is not None and top < 39 and h['longest'] >= 2 ** (top + 1):
                hwhy.append(f"`{k}`: {cl}'s longest hold {h['longest']} above its highest bucket {top}")
    cr = dict(creads)
    if isinstance(cr.get('futex-0'), dict) and isinstance(cr.get('futex-1'), dict):
        d = (cr['futex-1']['calls'].get(202, {}).get('takes', 0) - cr['futex-0']['calls'].get(202, {}).get('takes', 0))
        # 163 futex calls: 50 waits whose word differed, 10 past their deadline and 3 that parked take the lock; the 100
        # private wakes that find nobody are answered before it, and still counted as wakes that woke no one. An answer
        # sent back to the lock reads 163 takes.
        fx = dict(held_reads())
        w0 = None
        if all(isinstance(fx.get(k), dict) and fx[k]['futex'] is not None for k in ('futex-0', 'futex-1')):
            w0 = fx['futex-1']['futex']['wake0'] - fx['futex-0']['futex']['wake0']
        if d != 63 or w0 != 100:
            why.append(f'call 202 took the lock {d} times over the futex window and {w0} wakes woke no one (want 63 and 100)')
    last = [c for _, c in creads if isinstance(c, dict)]
    if why:
        fail('KLOCK-HELD-CALLS', '; '.join(why[:3]), why[3:])
    else:
        ok('KLOCK-HELD-CALLS', f"{len(creads)} reads: the calls' takes by class the header's, each call's inner cycles "
                               f"within its held cycles ({len(last[-1]['calls'])} call numbers at `{creads[-1][0]}`)")
    if hwhy:
        fail('KLOCK-HELD-HIST', '; '.join(hwhy[:3]), hwhy[3:])
    else:
        ok('KLOCK-HELD-HIST', f"{len(creads)} reads: holds binned within [timed - cpus, timed], each longest within its "
                              f"highest bucket ({len(last[-1]['hist'])} classes at `{creads[-1][0]}`)")
    iwhy = []
    hr = [(k, h) for k, h in held_reads() if isinstance(h, dict)]
    for k, h in hr:
        w, s = h['walks'], h['segments']
        if w is None or s is None:
            iwhy.append(f"`{k}`: no `klock-held {'walks' if w is None else 'segments'}` line")
            continue
        cyc = sum(h['cycles'].values())
        if w['path'] + w['copy'] > cyc:
            iwhy.append(f"`{k}`: path {w['path']} + copy {w['copy']} over the held cycles {cyc}")
        if s['claim'] + s['release'] > cyc:
            iwhy.append(f"`{k}`: claim-dispatch {s['claim']} + end-release {s['release']} over the held cycles {cyc}")
        if s['n'] > h['timed']:
            iwhy.append(f"`{k}`: {s['n']} segments for {h['timed']} timed takes")
        rd, rh, rt = h['reads'], h['read_hist'], h['ret']
        if rd is None or rh is None or rt is None:
            iwhy.append(f"`{k}`: no `klock-held {'reads' if rd is None else 'read-hist' if rh is None else 'return'}` line")
            continue
        if sum(rh.values()) != rd['n']:
            iwhy.append(f"`{k}`: {sum(rh.values())} reads binned for {rd['n']} counted")
        if rd['writable'] + rd['lookup'] + rd['copy'] > cyc:
            iwhy.append(f"`{k}`: the reads' writable {rd['writable']} + lookup {rd['lookup']} + copy {rd['copy']} over "
                        f"the held cycles {cyc}")
        if rt['n'] > s['n'] or rt['signal'] + rt['handback'] + rt['release'] > s['release']:
            iwhy.append(f"`{k}`: the return path's {rt['n']} splits ({rt['signal']} + {rt['handback']} + "
                        f"{rt['release']} cycles) against the segments' {s['n']} and end-release {s['release']}")
    if not hr:
        iwhy.append('no read of /proc/pax-held beside the calls reads')
    elif not iwhy and hr[-1][1]['every'] == 1:
        k, h = hr[-1]
        zero = [x for x, v in (('segments', h['segments']['n']), ('path', h['walks']['path']),
                               ('copy', h['walks']['copy'])) if v == 0]
        if zero:
            iwhy.append(f"`{k}` (the last read): {', '.join(zero)} 0")
    if iwhy:
        fail('KLOCK-HELD-INNER', '; '.join(iwhy[:3]), iwhy[3:])
    else:
        k, h = hr[-1]
        ok('KLOCK-HELD-INNER', f"{len(hr)} reads: walks, copies and segments within the held cycles; at `{k}` "
                               f"{h['segments']['n']} segments, path {h['walks']['path']}, copy {h['walks']['copy']}")

# Every kind: the kernel lock's door (kernel/interrupts' `pax_interrupt`) panics when a processor comes in from
# ring 3 still holding the lock; that line, verbatim, is SMP-KLOCK's red (the lock plant's name). Silent when green.
# SMP-PARK (every kind): the boot's own check that exec's parked-space table holds two held spaces at once and
# frees both once let go (kernel/sched's `park_selftest`); red on any other count or the table's PANIC.
park = re.findall(r'^sched: parked spaces: (\d+) held parked at once, (\d+) left once let go$', text, re.M)
pfull = re.findall(r'^PANIC sched: more parked spaces.*$', text, re.M)
if pfull or (park and park[0] != ('2', '0')):
    fail('SMP-PARK', pfull[0].strip() if pfull else f'{park[0][0]} held parked at once and {park[0][1]} left, want 2 and 0')
elif park:
    ok('SMP-PARK', 'two held spaces parked at once, both freed once let go')
klock = [ln.strip() for ln in re.findall(r'^PANIC klock: .*$', text, re.M)]
if klock:
    fail('SMP-KLOCK', klock[0], klock[1:])

# Every kind: kernel/sched's duplicate-running check (`take_next`) panics on a slot the run queue hands back that
# a processor still runs; that line, verbatim, is SMP-DUP's red (the W_CPU plant's name). Silent when green.
dup = [ln.strip() for ln in re.findall(r'^PANIC sched: slot \d+ running on two processors.*$', text, re.M)]
if dup:
    fail('SMP-DUP', dup[0], dup[1:])

# Every kind: kernel threads run on CPU 0 alone (stage 2's amendment to its contract's §3.6). Every
# /proc/pax-cpus the boot printed is read: an application processor's `runs` line must say `kthreads 0`
# (the count is cumulative, so the last read has the most). Green when one ran threads, silent when none did.
kseen, kmiss = {}, set()
for blk in re.finditer(r'^SMP-PROC (\S+) begin\n(.*?)^SMP-PROC \1 end$', text, re.M | re.S):
    for mm in re.finditer(r'^cpu (\d+) apic \d+ runs (.*)$', blk[2], re.M):
        if int(mm[1]) == 0:
            continue
        k = re.search(r'\bkthreads (\d+)\b', mm[2])
        if k:
            kseen[int(mm[1])] = max(kseen.get(int(mm[1]), 0), int(k[1]))
        else:
            kmiss.add(int(mm[1]))
if kmiss:
    fail('SMP-PIN', f'application processors {sorted(kmiss)} on a `runs` line with no kthreads count')
elif any(kseen.values()):
    fail('SMP-PIN', 'kernel threads ran on application processors: ' +
         ', '.join(f'cpu {i} kthreads {k}' for i, k in sorted(kseen.items()) if k))
elif kseen:
    ok('SMP-PIN', f'no kernel thread on application processors {sorted(kseen)} (kthreads 0 each)')

# Every kind: no allocation on any processor (the stage 2 contract's §3.7 (c) as amended): the kernel says in every
# /proc/pax-cpus the boot printed that its heap was not started, so the runtime can allocate nothing, locked or not;
# an allocation anyway panics by name (`heap: alloc before heap.start`), and that line is this row's red verbatim
# (the plant apalloc's: an application processor allocating before kernel/klock's `enter`).
heap_panics = re.findall(r'^PANIC heap: .*$', text, re.M)
heap_reads = [re.search(r'^heap-started (\d+)$', blk[2], re.M)
              for blk in re.finditer(r'^SMP-PROC (\S+) begin\n(.*?)^SMP-PROC \1 end$', text, re.M | re.S)]
heap_off = [h[0] if h else 'no heap-started line' for h in heap_reads if not h or h[1] != '0']
if heap_panics:
    fail('SMP-NOHEAP', heap_panics[0], heap_panics[1:])
elif heap_off:
    fail('SMP-NOHEAP', f'a /proc/pax-cpus that does not say `heap-started 0`: {heap_off[:3]}')
elif heap_reads:
    ok('SMP-NOHEAP', f'the heap not started (`heap-started 0` in each of {len(heap_reads)} reads of /proc/pax-cpus), no heap panic')

# px166 (stage 3a, unit 1): the test-built kinds with lockled (--lockled; their boots all have `pax.smpdebug`): the ranks
# checked from the start, and no word taken out of rank anywhere in the boot
LOCKLED_KINDS = ('end-nooff', 'panic', 'panic2', 'leave', 'ledger', 'memory', 'panicbusy', 'execspace', 'owncall', 'wake',
                 'pickdeaf', 'placework', 'pickwork', 'pickclash', 'picksame', 'exitoff', 'futexoff', 'remap', 'rsscheck',
                 'tscwait', 'tscfallback', 'zerocheck', 'text', 'acct', 'rp3b', 'stackgive', 'exitnotice', 'readoff', 'readfast')
if a.lockled and a.kind in LOCKLED_KINDS:
    why = []
    if SMPDEBUG_LINE not in text:
        why.append(f'no `{SMPDEBUG_LINE}` line')
    named = re.findall(r'^testwords: LOCK-RANK .*$', text, re.M)
    if named:
        why.append(f'a LOCK-RANK line: {named[0]}')
    if why:
        fail('LOCK-RANK-CLEAN', '; '.join(why), named[1:3])
    else:
        ok('LOCK-RANK-CLEAN', 'the ranks checked from the start (`pax.smpdebug`), no word taken out of rank')

# The test build's record tails (tests/mpx6-smp.d/record-tail.patch): a record of two pages, each application
# processor's own store on the second page, every one read back by the boot processor's private-state check
TAIL_RE = re.compile(r"^cpus: record tails: (\d+) of (\d+) read back, each its processor's index, at byte (\d+) of "
                     r"records of (\d+) pages$", re.M)
if a.lockled and a.kind in LOCKLED_KINDS and a.smp >= 2 and re.search(r'^cpus: application processors idle ', text, re.M):
    tails = TAIL_RE.findall(text)
    if len(tails) != 1:
        fail('SMP-RECORD-TAIL', f'{len(tails)} `cpus: record tails:` lines after the bring-up, one wanted (the test '
                                'build\'s record tails: a fault at the first store or read past a mapped page says none)')
    else:
        k, m, at, pages = (int(x) for x in tails[0])
        why = []
        if m != a.smp - 1:
            why.append(f'{m} windows read, {a.smp - 1} wanted')
        if k != m:
            why.append(f'{k} of {m} tails read back as their processors\' indexes')
        if at < 4096 or pages < 2:
            why.append(f'the tail at byte {at} of records of {pages} pages, not past the first page')
        if why:
            fail('SMP-RECORD-TAIL', '; '.join(why))
        else:
            ok('SMP-RECORD-TAIL', f'{k} of {m} application processors stored their index at byte {at} of their records, '
                                  f'on the second of {pages} pages, and the boot processor read every one back')

# SMP-PAGE: /proc/pax-cpus is one page; the processors' lines it could not hold are counted by a last line `more N`
# (kernel/procfs's paxcpus). Every read the probe copied, and its word on the reads it parsed itself
PROC_COPIES = re.findall(r'^SMP-PROC (\S+) begin\n(.*?)^SMP-PROC \1 end$', text, re.M | re.S)
PAGE_SAID = re.findall(r'^SMP-PAGE (more .*)$', text, re.M)
if PROC_COPIES or PAGE_SAID:
    cut = []
    for t, body in PROC_COPIES:
        m = re.search(r'^more (\d+)$', body, re.M)
        if m:
            written = re.findall(r'^cpu (\d+) ', body, re.M)
            cut.append(f'`{t}` ({len(body.encode())} bytes) ends at cpu {written[-1] if written else "none"} with `more {m[1]}`')
    cut += [f'the probe: {x}' for x in PAGE_SAID]
    if cut:
        fail('SMP-PAGE', f'/proc/pax-cpus ran out of its page: {"; ".join(cut[:4])}'
             f'{f" (and {len(cut) - 4} more)" if len(cut) > 4 else ""}: the rows that read every processor\'s line '
             'judge the page, not the kernel')
    else:
        ok('SMP-PAGE', f'{len(PROC_COPIES)} reads copied ({", ".join(t for t, _ in PROC_COPIES[:6])}'
           f'{", …" if len(PROC_COPIES) > 6 else ""}), every processor\'s line written; the probe said no read of its '
           'own ran out')

sys.exit(1 if red else 3 if unread else 0)
