# The memory calls off the kernel lock: a per-space `mm` word and a frames word (written before the first change)

Base: trunk `ce322118` (stage 3a's first unit, lock ranks and the ledger per lock word, merged). This is stage 3a's
second unit, and the first to change the shipped kernel. Nothing here is a timing claim. Every reading is a share
inside one boot, a count, or a correctness row.

## Why
At four jobs the build's `brk` and `mmap` hold the kernel lock 0.69-0.83 of all hold time. In the ledger kind's load,
`munmap` holds 0.78-0.86 of it. These calls touch one process's page tables and kernel/frames, and nothing else the
kernel lock covers. So they come off it first.

## The words
| word | rank | where | covers |
|---|---|---|---|
| the kernel lock | 0 | kernel/klock | everything below does not |
| tcp, udp, ip, icmp, arp, net | 10-15 | kernel/sync | as now |
| **mm**, one per space | 16 | a word in the area of the process that owns the space | the space's page tables; the vm words of every area whose calls use that space; the peak count |
| **shoot** | 17 | kernel/sync | one shootdown request at a time |
| console, heap | 20, 21 | kernel/sync | as now |
| **frames** | 22 | kernel/sync | kernel/frames' bitmaps, hint and counts, inside `alloc` and `free` only |

**Placement.**
- The mm word belongs to the space, not to the caller's area. A vfork child runs in its suspended parent's space
  while the parent's other threads may still run there, so `sched.mm_take` resolves the word from the thread: the
  word of its leader when that leader owns its space, else its vparent's, up the chain.
- frames is innermost, because the heap grows by `frames.alloc` while holding its own word.
- shoot and frames each sit alone in a 64-byte line after kernel/sync's eight words.

**The mm and shoot spins answer the shootdown mailbox,** as `klock.enter`'s spin does. They live in kernel/tlb, since
kernel/sync cannot import it.

**Why nothing deadlocks:**
- Every mm take happens under the kernel lock, so at most one processor ever waits for an mm word. Off the lock, an mm
  word is only given back. `sched.mm_take` checks this by name.
- An off-lock holder never waits for the kernel lock or for an mm word. It waits only for frames, whose holders never
  wait, and for shoot, whose holder waits only for answers, which every spinner gives.

## The calls that leave the kernel lock
`brk`, private anonymous `mmap` (PROT_NONE reservations included), `munmap`, `mprotect` and plain `mremap`.

kernel/user's dispatch wraps them:
1. Holding the kernel lock, take the caller's space's mm word.
2. Check that the thread has not been ended in place, and that the word still guards its live PML4.
3. Decide by the fallback rule below.
4. Give the kernel lock back (`klock.give_for_call`) and run the call under mm alone, interrupts off as today.
5. Give mm back, then take the kernel lock again (`klock.take_after_call`). The kernel lock is never taken while
   holding mm.

**Step 5 without the lock.** Most calls have nothing left to do under it. So, with mm given back and interrupts still off,
`goes_back` opens the return permit that the clock and read answers use (kernel/sched), reads every duty the locked way out
would do, and commits. Then it stores the answer, keeps the call's time as a fast return's (`sched.call_over`), and the frame
goes back to the program. The kernel lock is not held from there on, and that is how `serve`, `syscall` and kernel/interrupts
know to pass the frame on untouched. The call takes the lock again as above when:
- the permit refuses or is revoked: a signal, tracer, stop, step, end, reschedule or due journal commit is owed;
- its answer is an error, which may owe a line by name, or memory was short, which may run it again;
- a shootdown's line is owed (`tlb.say_busy`);
- a tracer's stop resumed it (`pax_trace_resume_syscall`), whose way out holds the lock.

In every one of these nothing has been written yet, and the work is not done again. An idle processor is not sent a waiting
thread from this way out, as from the other fast returns: the next tick or locked call does it. Rows: MEM-NO-RETAKE, MEM-SAME
and MEM-BACK-SIGNAL (tests/mpx6-smp.d/memcall-runtime.py); RPERMIT-REACH holds `goes_back` to the permit's rules.

**The fallback rule.** A call leaves the kernel lock only when all of these hold:
- the caller owns its space (a vfork child's calls stay);
- an `mmap` is private and anonymous, with no descriptor and not shared, and with MAP_FIXED it overlaps no record;
- a `munmap` or `mprotect` range overlaps no record;
- `mremap` has a nonempty, aligned old range overlapping no record, a valid new size, and no flag except
  optional `MREMAP_MAYMOVE`. The extension must be empty or the search must find a separate free range;
  neither operation can overwrite a record. A private file mapping is still a record;
- `brk` always qualifies.

Everything else stays under the kernel lock and takes mm inside it: file and shared mappings, `/dev/zero`, other `mremap` calls,
`msync`, `madvise`, faults, and every other site in the census. The decision is made once, before the kernel lock is
given back.

**Three rules for code that runs off the lock:**
- It answers shootdowns at every page, so a long eager `mmap` cannot outlast the shootdown's 1 s bound.
- It makes no runtime allocation. The runtime's ambient slot is one kernel-wide word until the heap unit.
- It reads nothing of the scheduler's: the area and the PML4 are passed in.

### Moving a mapping

The space's word excludes faults, fork, exec and other mapping changes, not user instructions. Each
present page gets a supervisor-only destination entry first. A failed allocation removes those aliases
without freeing the original frames. On success the kernel removes consecutive source entries with the
same user-access bit in runs of up to 256. It waits for the old translations to be invalidated before
making that run accessible at its new addresses. No allocation remains once the first source page goes.
A hole stays a hole, a guard stays inaccessible and the underlying bytes never move. The operation does
not promise a snapshot of stores that race an unmap. A refusal is returned to the syscall entry as a
number and published to the process area only after the kernel lock is back and the caller still lives.

The `remap` boot of `tests/mpx6-smp` uses a separate test kernel. It counts lock ownership at the
work itself, checks small searches against the old page walk, measures sparse growth and relocation,
and checks the old translations, updates from a sibling, rollback on allocation failure, and races with
faults, munmap, fork and exec. The longest measured syscall 25 hold is printed, not a time gate.

## Everyone who must take mm, and how a miss is caught
**The census lists every call outside kernel/vm and kernel/paging** that touches a user space's tables or an area's vm
words: kernel/user, uaccess, tree, futex, signal, trace_mem, procfs, files, process, elf and sched. Three kinds of
site are exempt by name:
- kernel-half unmaps;
- the test kernels;
- the free of a parked space, which no word guards and which runs under the kernel lock once no CR3 holds it.

**A miss is caught three ways:**
- **MM-CENSUS** (static, gated): every such call sits in a function that takes the word first. It is red at trunk,
  listing every site.
- **Kind 5 in the test build:** a user page table written while holding no mm word taken for that space. This also
  catches taking the wrong word.
- **A plant:** uaccess's check-then-copy without the word.

## Teardown
**The reap, exec, the area's move at a sibling's exec, and a fatal end** all run under the kernel lock and take
the space's mm word first.
- **A thread's exit does not spin for the word under the kernel lock.** It asks `sched.mm_exit`, which each round, under
  the lock, returns at once if the thread was ended in place or is the last thread, and otherwise tries the word. If the
  word is busy it reserves it, gives the kernel lock back, waits for the word to be free, retakes the lock and tests
  again from the start, so it re-reads its state each time. There is no locked fallback. The thread writes its clear-tid
  word and wakes only once it holds the word. After 10 s of waits, timed from the clock the scheduler measured at boot
  rather than a nominal TSC rate, it panics by name.
- An off-lock call takes the word before it gives the kernel lock back, so it never starts against a space that is
  ending.
- An ending that comes later waits for the call in flight, answering shootdowns.
- `mm_take` refuses an ended thread. So an exec's parked space, still loaded by siblings ended in place, is touched by
  nothing but its free.
- The mm word travels with the area when it moves.

## Shootdowns
**The requester holds shoot,** plus either the kernel lock or that space's mm word. The mailbox, its three service
points and its 1 s bound stay. Two service points are added: the new spins, and kernel/vm's per-page loops while a
call runs off the lock.

**The end's STOP can now meet a requester waiting for answers.** Before this unit, every requester held the kernel
lock, as the end's sender does. So the requester's wait answers its own mailbox, where only a STOP can be, and counts
a STOPPED target as answered.

**Batching** is not in this unit.

## Interrupts off for the whole call
**What the processor loses.** Over a long call it loses its ticks: one stays pending and the rest fold into it.
- If it is CPU 0, sleepers everywhere wake late by up to the call's length.
- Time does not drift, because kernel/clock reads the HPET.
- Charges stay exact, because they are TSC cycles.
- Today the whole machine loses those ticks for such a call. After this unit only that processor does.

**What can ask it for something,** now that it may be doing memory-call work:
- a kernel-half INVLPG: it waits, panics after 1 s, and is answered per page;
- the end's STOP: it polls for 1 s and names a late processor;
- a panic's STOP: it polls for 100 ms;
- the test build's op 3;
- RESCHED: nothing waits for it, so it is taken when the call ends.

## Rows
| row | gated | what |
|---|---|---|
| MM-OFF-KLOCK | yes | `brk` and `mmap` under 5% of the kernel lock's hold cycles at four jobs of the build (test kernel), and `munmap` under 5% in the ledger kind. Red at trunk in every boot. The ledger-kind half failed at the first readings and is now printed as a named miss (see the end of this note) |
| MM-MUNMAP-HOLD | yes | added after the first readings: `munmap`'s kernel lock time a call in the ledger kind, at most three `getpid` holds, at 2 and 4. Red at trunk |
| MM-KLOCK-USE | yes | added after the first readings: the kernel lock held under 0.35 of the ledger kind's window at 2, printed at 4. Red at trunk |
| MM-CENSUS | yes | static, above |
| MEM-FRAMES-EXACT | yes | the memory kind at 2 and 16: processes and threads churning `brk`, `mmap`, `munmap` and `mprotect` with faults; after they exit and the reap settles, free memory is exactly what it was. A test-build audit adds that every user leaf's frame is marked used and none is in two leaves unless it is borrowed |
| MEM-BRK-ONE | yes | two threads racing `brk`: one break, every page under it readable and writable, the page above it not mapped, and no frame lost |
| MEM-TLB | yes | 64 rounds: a reader loads a page on one processor while its sibling `munmap`s it on another; once the sibling says so, the reader's next load must fault |
| MEM-CONVOY | printed | one thread's eager 64 MiB `mmap` while its sibling calls `brk`: the call's time, the sibling's wait, the other processors' longest kernel lock wait |
| MEM-END | yes | the memory kind ends while another process's `munmap`s are asking shootdowns: every processor stops, no panic |
| LOCK-RANK-CLEAN | yes | as before, with mm, shoot and frames ranked and kinds 4 (switched holding a word), 5 and 6 (a runtime allocation holding no kernel lock) |
| LOCK-WAIT | printed | per word: contended (the first look found it held, or the first exchange failed), slow (over 10,000 cycles without either), takes, spin share, the longest single wait |
| KLOCK-WAIT | printed | as before, with the longest single wait |
| TESTWORDS-LEDGER-ELF | yes | the marks, and the head's shipped kernel built twice from two separate clones, equal but for the stamp |

**Before any lock moves,** LOCK-WAIT's new contended count answers the first unit's open question: ip showed
acquisitions over 10,000 cycles although every taker holds the kernel lock.

## Plants
| plant | what it breaks | forced by | red |
|---|---|---|---|
| `framesgap` | `frames.alloc` without the frames word | `pax.framesgap=US`, a gap between finding a free bit and claiming it | MEM-FRAMES-EXACT |
| `brkgap` | the mm word given back between `brk`'s check and its mapping | `pax.brkgap=US`, the same gap held open | MEM-BRK-ONE |
| `noshoot` | off-lock `munmap` frees its frames without the shootdown | 64 rounds a boot | MEM-TLB |
| `mmrank` | frames taken before mm | the first `mprotect` | LOCK-RANK-CLEAN |
| `uaccessbare` | uaccess's check-then-copy without the word | static | MM-CENSUS |
| `stopdeaf` | the requester's wait neither answers its own STOP nor counts a STOPPED target | `pax.shootslow=US`, every request's wait held open | MEM-END |

## Predictions, with what would falsify each
- **MM-OFF-KLOCK:** 0.00-0.02 of the hold cycles. Falsified at 0.05.
- **The kernel lock's use at four jobs:** from 0.83-0.89 of the wall to 0.15-0.35. Falsified over 0.5.
- **KLOCK-WAIT:** 5-20% at four jobs of the build, and 2-15% at four in the ledger kind. Falsified over 30%.
- **frames:** spins under 5% of the window. Falsified over 10%.
- **mm and ip:** contended 0 in the build and ledger kinds, whose workers are separate processes.
- **The memory kind's ordinary churn:** the longest single mm wait is under 5 ms at 2 and under 50 ms at 16; the
  longest kernel lock wait is under the same plus 1 ms.
- **MEM-CONVOY:** the sibling's wait, and the other processors' longest kernel lock wait, are each 0.5-1.5 times the
  `mmap`'s own time, which should be 15-60 ms at 2. Over any of these is a finding, not noise.
- **The mean `mmap` hold** (now an mm hold): within 20% of today's 3.7-5.3 ms.

## After the first readings (2026-11-28): one prediction failed
**What failed.** MM-OFF-KLOCK predicted that `munmap` would hold 0.00-0.02 of the kernel lock's hold cycles in the
ledger kind, falsified at 0.05. The head's first full readings gave 0.10 at 2 processors, then 0.09 at 2 and 0.10 at 4.

**Why the premise was wrong.** The prediction assumed that once `munmap` runs off the lock, the rest of the load
dominates the hold cycles. In the ledger kind it does not.
- Off the lock, a `munmap` still holds the kernel lock twice. The first hold, on entry, covers the dispatch, the mm
  word's take, the checks and the give. The second is the retake before the call returns.
- Each of those holds is about one `getpid`'s size (0.7-0.9 us).
- The rest of that load is calls just as small: the worker's eight `getpid` calls, a 512-byte pipe write and read, and
  an `mmap`. So `munmap`'s two small holds are still a tenth of the hold cycles.
- The fallback did not run, and the lock was given back.

**What the split did change,** in the same kind:

| | trunk | the head |
|---|---|---|
| `munmap`'s time under the kernel lock, a call | 108.6 us at 2, 89.0 us at 4 | 1.4-1.7 us at 2, 1.9 us at 4 |
| the same in `getpid` holds | 122 at 2, 81 at 4 | 1.80-2.05 at 2, 1.75 at 4 |
| the kernel lock's held fraction of the window | 0.98 at 2, 0.97 at 4 | 0.17-0.18 at 2, 0.35 at 4 |

**The claim, restated before the record, with its falsifiers:**
- **MM-MUNMAP-HOLD:** in the ledger kind at 2 and at 4, `munmap`'s time under the kernel lock a call is at most three
  `getpid` holds measured in the same window. The worker's eight `getpid` calls to each `munmap` count the calls.
  Falsified at more than three, at either count.
- **MM-KLOCK-USE:** the kernel lock is held under 0.35 of the ledger kind's window at 2. Falsified at 0.35 or more. At 4
  it is printed, not gated.
- **MM-OFF-KLOCK in the build** keeps its bound: `brk` and `mmap` under 0.05 of the hold cycles at four jobs. It read
  0.00 (an upper bound) and 0.01.

These bounds were set after the readings above were seen, so the record is their first test. Both new rows are gated
where the timed bounds are, and printed elsewhere.

**Kept in sight:** every ledger-kind boot still prints MM-OFF-KLOCK's reading against its old bound, as
`MISS MM-OFF-KLOCK`. It is never red.

**A second prediction failed: the kernel lock's use at four jobs of the build.** It was predicted at 0.15-0.35 of
the wall, falsified over 0.5. It read 0.50, then 0.53.
- The largest key there is `execve`, at 0.21 of the holds: 12 holds of 19.9 ms each, against 9.3 ms each at one job.
  `execve`'s memory half belongs to the next unit.
- The file calls' holds grow at four jobs too (`statx` 18.3 to 36.4 us, `getdents64` 10.1 to 33.4 us).
- The build prints this reading in every boot as `MISS MM-BUILD-USE`, beside MM-OFF-KLOCK's. It is never red, and
  this unit changes nothing for it.

**The memory kind's waits, read where they were meant.** The predictions for its ordinary churn and its convoy were
exceeded in every boot of the head. Those boots carry the plants' forcing words, though, and their gaps set exactly
these figures: `pax.framesgap=20` adds 20 us to every frame allocation, so the convoy's 16,384 pages take 327.7 ms of
its 356 ms. A second image, `memplain`, runs the same kind at 2 and 16 without the forcing words. The predictions are
judged there:
- the churn's longest mm and kernel lock waits;
- the convoy's three clauses: the `mmap`'s time, the sibling's wait and the longest kernel lock wait.

The forced boots print the same figures and say why they are not judged; a green head is green in both. Each longest
wait is now said with the call it was made in and its holder's call.

**Not in this unit:** returning from a memory call without retaking the kernel lock would remove the second hold.
That changes the system call's return path, so it is left to a later unit.

## The memory call's entry, off the kernel lock (2026-11-28)
**Why.** In the memory kind at 16 processors, a memory call that found its space's mm word busy spun for it holding the
kernel lock. Every other processor then waited for the kernel lock behind it, and the convoy filled the window:
- the memory calls' entries spun 82-91% of the churn's window for an mm word under the kernel lock;
- an `mmap`'s longest kernel lock hold, 255.68 ms, was that entry's own mm wait;
- the lock was held 0.99 of the window.

**What changed.**
- **The try.** The entry looks at its word under the kernel lock. If another processor holds it, the entry reads that
  processor's give count (the mm words it has given back) and looks at the word again.
- **The wait.** If the same processor still holds the word, the entry gives the kernel lock back and waits for the
  count to move, answering its own shootdowns. Then it takes the lock again and tries from the start.
- **The take.** A word that reads free is taken at once: no processor can take an mm word while this one holds the
  kernel lock.
- **The bound.** After four rounds the entry waits under the lock, as every other take does, so a bounded convoy
  replaces an entry that starves.
- **Unchanged:** every other mm take, and the rule that only the kernel lock's holder takes an mm word.

**Why the wait reads the holder's processor, not the word.** The word lives in a process area, and areas are unmapped:
a sibling's exec moves the old leader's area, and a reap frees a collected slot's. A wait that polled the word could
still be reading it after an exec ended its thread and moved the area, and then fault in the kernel. Processor records
are mapped before their processor runs and never unmapped.
- **The count cannot be missed.**
  - Each processor writes its own count, after the word's release store, and the count only grows.
  - The entry reads it between two looks that see the word held. No processor can take a word meanwhile, so the
    holder's give of that word moves the count past the value read.
  - A thread never leaves its processor holding a word, so the give is that processor's.
- **A holder that goes away** still ends the wait.
  - A holder ended in place finishes its call and gives the word back.
  - A holder stopped for the end, or for a panic, stops every processor: the waiter answers its own STOP in the wait.
  - Failing both, the wait ends at the shootdowns' 1 s bound.

**Predictions, with what would falsify each.** Memplain, the memory kind without the forcing words, unless said:
- **MM-ENTRY-OFFLOCK:** the entries' spin under the kernel lock falls under 0.1% of the window at 2 and 16. Falsified at
  1%, the row's gate.
- **Fallbacks:** none at 2, and under 1% of the waits off the lock at 16. More would mean the entry starves.
- **Waits:** the longest mm wait under the kernel lock, now only faults, copies and teardowns, is under 5 ms at 2 and
  under 50 ms at 16. The longest kernel lock wait at 16 is under 51 ms.
- **The lock's use at 16:** 0.10-0.40 of the window. Falsified at 0.5. Each processor's kernel lock spin at 16 is under
  30%, falsified over 40%.
- **The lock's use at 2:** 0.03-0.08. Falsified at 0.15.
- **The build is not expected to move.** Its mm waits are made in the middle of other calls (copies to user memory,
  `execve`, exit), not at the memory calls' entries, whose spin there read 0.01% of the window.
  - Its lock use stays 0.50-0.56 at four jobs, falsified under 0.47 or over 0.60.
  - Its kernel lock spin and its mm contention stay where they were, and their named misses stay.
- **The guards:** MEM-EXEC-WAIT and MEM-VFORK-WAIT are green in every boot.
  - In the forced image, at least one waiter is refused after an exec ended it, and at least one vfork child's wait
    ends at its own word. That shows the window was hit.
  - A plant that restores the poll of the word faults in MEM-EXEC-WAIT. MEM-VFORK-WAIT stays green under it, since the
    parent's word reads free before its area is reaped.

## The first readings of the entry, and a reservation (2026-11-28)
**What the first readings showed.**
- **At 2 processors every prediction held:** the entries' spin under the kernel lock read 0.07% of the window, no
  entry fell back, and the lock was held 0.05 of the window.
- **At 16 processors on 6 host cores, the spin fell from 82-91% to 6.11%.** The lock's hold fell from 0.99 to 0.31, and
  the churn made almost five times the calls. That is still over the 1% bound, because 94 of 1,430 waits ran out their
  four rounds and waited under the lock.
- **Every contended word in the churn has exactly two users,** a thread and its sibling. So the waiter lost each race
  to its sibling. The sibling, having just given the word back, was already running and called again first. The
  kernel lock is an unordered test-and-set, and the waiter's virtual processor was often descheduled by the host.

**What changed.**
- **The reservation.** A memory call that finds its word busy reserves the word's next call for itself, under the
  kernel lock.
- **Yielding.** Another thread's call that then finds the word free but reserved yields. It waits off the lock until
  the reserving thread's processor gives a word back, or that thread leaves its processor, and tries again.
- **The two users alternate.** Neither waits under the kernel lock.
- **Unchanged:** the four-round fallback stays as the bound, and every take is still made under the kernel lock.

**Why it stays live and safe.**
- **A reserving thread is always on its processor:** it holds the reservation only inside its call's entry, which
  never switches.
- **A yielding call waits at most the 1 s bound a round,** even if the host pauses that processor. After four rounds it
  takes the word under the lock, which ignores reservations.
- **Faults, copies, futex keys, `/proc`, fork, exec, exit and the reap ignore the reservation.** They can delay a
  reserving call, but only until its fallback, and they cannot take a word off the lock.
- **A reservation whose thread has ended, been replaced in its slot, or left its processor is stale.** The next call
  that finds it clears it, and the boot prints how many it cleared.
- **The wait still reads only processor records and slot words,** never the word's area.

**Predictions, with what would falsify each:**
- the entries' spin under the lock stays under 0.1% of the window at 2 and 16 (the bound stays 1%);
- no entry falls back at 2, and fallbacks stay under 1% of the waits at 16;
- at 16, at least 99% of the entries that waited are served by their third round, falsified if 1% or more reach the
  fourth.

**What it does not change.** At 16 the longest mm wait under the lock (95.56 ms, a futex behind a `munmap`) and the
longest kernel lock wait (192.35 ms) are past the predictions. Their causes are outside this unit:
- the single shoot word, through which every shootdown passes, held 78.6% of the window at 16;
- a futex's wait for an mm word under the kernel lock;
- an unordered kernel lock on a host with fewer cores than processors.

Batching shootdowns comes next.

## pax#850: no wait for a space's own word under the kernel lock (2026-12-14)
**Why.** pax#650's retry covers the calls it names. Every other call still took its space's word under the kernel lock
for each copy (`sched.mm_take`, `tlb.lock`), and when a sibling's memory call held the word off the lock, it spun there
with interrupts off for the rest of that call. Every other processor's entry waited behind it, ticks included. On a
16-processor desktop machine (pax#850), a task's 32 MiB `mmap` beside its sibling's `clock_gettime` gave
whole-machine stalls up to 57 ms, and 32 CPU-seconds with interrupts off in 30 s.

**The rule it rests on.** Only the kernel lock's holder takes an mm word, and the only holder another processor can see
is a memory call off the lock (kernel/user's `mem_call`). So a word that reads free at some point of an unbroken hold
stays free, or this processor's, until the hold ends.

**The gate** (kernel/sched's `mm_gate`), at depth 1 and before any effect:
- It reads the running thread's word.
- If the word is busy, it reserves the word's next memory call for the thread (amendment 13's rule), gives the lock
  back, waits off it for the holder's give count to move (`mm_wait_free`), takes the lock again and looks again.
- It takes nothing across a wait, so nothing needs revalidating.
- A free word reserved for the thread itself is unreserved with one uncontended take and give, so an entry that
  deferred to the thread stops waiting.
- The rounds are unbounded and off the lock. The reservation makes the sibling's next entry yield, and every other take
  is made and given back inside one hold.
- At a deeper level (a tick nested on a kernel thread that switched to this one) it does nothing.

**Where it stands:**
- `user.serve`'s head, for every system call but the memory calls (their entry already waits off the lock), pax#650's
  retries and the calls that touch no user memory (getpid, getppid, gettid, the four id reads, getpgrp, sched_yield).
  A caller ended in place while it waited departs with no effect.
- Not `exit_group`. A group's end is made in one hold, as before the gate, so a sibling still waiting off the lock for
  the word (pax#650's retry) is ended in place before it copies, and is refused (MEM-OWNCALL-ENDED; owncall.py's
  preflight holds the exemption by name). Gated, the end waited off the lock, the sibling took the word first and wrote
  its output.
- `signal.on_return`, just before a signal is taken. A wait there sends the loop round again.
- `signal.fault`, for every vector but the page fault's, which retries already.

**`vm.cut_maps`** reads each space's records without the word and takes the word only for a space that maps the file.
That read is safe because records are written under the kernel lock alone: a call off the lock never overlaps one, and
a private anonymous `mmap` makes none.

**What still waits under the lock.** These take another process's word, and wait only while that process's sibling is
inside an off-lock memory call:
- ptrace PEEK/POKE and /proc/<pid>/mem;
- /proc/<pid>/status and stat;
- a cut of a file that the process maps.

A group's end (`exit_group`) takes its own word twice, for the census at `remap_line` and for the drops at
`files.close_all`, and each take waits under the lock for a sibling's call still in flight, one call long. Waiting off
the lock there would let the group's other threads run first; ending them first would leave a dead leader's space to
the reaper while the caller still runs in it.

The retries' four-round fallback (`mm_take_last`) stays. A fair kernel lock (pax#851) removes the race it bounds.

**Rows:**
- MM-SPIN-UNDER-KLOCK (tests/mpx6-smp's memory kind and memplain, at 2, 4 and 16): the copy convoy. One thread maps and
  unmaps 32 MiB for 1.5 s while its sibling makes clock_gettime, gettimeofday, a pipe's write and read, poll,
  ioctl(FIONREAD) on a pty's master and a zero nanosleep. The ledger's mm `contended` count over the step must be 0.
  Trunk is red at about one wait per call of the mapping thread. A pipe's FIONREAD is -ENOTTY here and copies nothing;
  the row's first form asked it of a pipe, so its ioctl count was 0 on every kernel and the row could not be forced.
- `mmgate waits` in /proc/pax-klock (the test build) is the gate's count of waits off the lock.

**Not on another thread's stack** (pax#1109). A signal's delivery reaches the gate after a switch too, while the processor
still stands on the outgoing thread's stack. That thread has no processor any more: with the lock given back there, another
one resumed it, or freed its stack, under this one. The delivery now asks first (kernel/klock's `stray_stack`), does not
pass the gate there, and waits for the word under the lock, as at a depth other than 1. The question is the delivery's
and not the gate's: most system calls pass the gate, and none of them has switched yet. The copy convoy can so come back for a signal
delivered straight after a switch while a sibling's memory call runs; how often is not measured. Every other give checks
its stack and stops the kernel by name. STACK-GIVE-STATIC (tests/mpx6-smp.d/stack-give.py) walks the calls from what runs
after a switch to every give.

