# px259 — One aligned load for a futex's word

The first of four steps toward answering futex calls that neither sleep nor wake without the kernel lock. This step
stands alone: it changes no lock, no error and no wake path, only how a 4-byte user word is read.

## 1. What and why

`futex(FUTEX_WAIT)` compares the word at `uaddr` with `val` and parks the caller when they are equal. PAX makes that
comparison under the kernel lock and the space's mm word (`kernel/futex`'s `prepare`, `uaccess.get(pml4, uaddr, 4)`).
`uaccess.get_held` read the word as four separate volatile byte loads, high byte first, each after its own page check
and translation. Neither lock stops another thread of the process from storing to the word from ring 3 on another
processor, so the four loads could straddle a store and compose a value the word never held: a sibling storing only
1 and 256 (aligned 32-bit stores) can be read as 0 (bytes taken across 1 -> 256) or 257 (across 256 -> 1).

A wait whose expected value was never in the word could then match: with a zero timeout it answers -ETIMEDOUT where
Linux answers -EAGAIN; untimed, it parks although nobody owes it a wake, and sleeps until some later wake (or
forever). A store that is followed by a wake is not lost (the waker waits for the lock). A torn mismatch is harmless:
it is linearizable after the store. On one processor nothing can tear (a call runs with interrupts off and no other
store runs), so the defect was live on every SMP boot and on no single-processor one.

Now an aligned 4-byte read (every futex word: a misaligned one is -EINVAL before the read) is one page check and one
volatile 32-bit load through the HHDM, zero-extended. An aligned doubleword never crosses its page and is accessed
atomically on x86-64 (Intel SDM vol. 3A, "Guaranteed Atomic Operations"); wolf compiles a volatile access as exactly
one access of its width (spec 02, `[mem.unsafe.volatile.2]`). Other widths and unaligned words keep the byte loop.
Every other aligned 4-byte `uaccess.get` (ioctl and socket option integers, among others) gets the same whole read.

## 2. Rows

- MM-FUTEX-LOAD (static, `tests/mpx6-smp.d/futex-entry.py`): `uaccess.get_held` begins with exactly the aligned
  branch (one page check, one `*u32` volatile read) before the byte loop, `uaccess.get` calls it, and `futex.prepare`'s
  final compare still goes through `uaccess.get(pml4, uaddr, 4)` (the futexoff image's hook edits that line). Its
  self-test refuses the branch restricted to 8-aligned words, a 16-bit read, a negated page check and another width.
- MM-FUTEX-ATOMIC (the futexoff kind, 4 and 16 processors): a word in the last four bytes before a `PROT_NONE` page,
  a sibling thread storing 1 and 256 in turn, 8,192 zero-timeout waits for 0 and 257. Green: every wait -EAGAIN, the
  writer made progress during them, and the edges hold (bit 31 set zero-extends: an equal value is -ETIMEDOUT, a
  different one -EAGAIN; the protected page -EFAULT; a misaligned word -EINVAL). Red: `observed a value never
  stored` when any wait matched. A tear needs the store to land between two byte loads, so the row shows the old
  read only when the race is met; a green on the old read is no witness.
- Both rows were committed before the change, and both read red there on a KVM host: MM-FUTEX-LOAD by construction,
  MM-FUTEX-ATOMIC because the race was met (section 4).

## 3. Control

`px259-plant-load8`: the single load taken only for 8-aligned words (the contexts' fingerprints declared again for
it, so the plant is the one defect). The test word sits at page offset 4092, 4- but not 8-aligned, so the futex
compare falls back to the byte loop. Predicted: `FAIL MM-FUTEX-LOAD expected one aligned 32-bit read before the byte
loop`, and, when the race is met, `FAIL MM-FUTEX-ATOMIC smp=4 futexoff: observed a value never stored` (and smp=16).

## 4. Evidence index

- `notes/mm-contexts.json`: 47 contexts' effect-closure fingerprints declared again (every one reaching
  `uaccess.get_held`); class and boundary unchanged, MM-CENSUS green.
- The compiled object (native tier, wolf 0.2.35) has the branch as one `movl (%rax), %eax` after the translation;
  the byte loop's loads stay `movzbq`.
- Guest rows, one sealed take on a KVM host (16 processors), each commit its own `tests/mpx6-smp` with the futexoff,
  one, nosmp, memory, wake and exitoff kinds, native tier, BIOS. The commits were the same changes on a later base
  (the kernel lock's wait, held and futex outcome counters); this branch moves them to trunk unchanged but for the
  re-declared fingerprints.
  - before the change (rows): `FAIL MM-FUTEX-LOAD expected one aligned 32-bit read before the byte loop`, and
    MM-FUTEX-ATOMIC red at both widths. The race was met: 1,850 of the 8,192 zero-timeout waits at 4 processors and
    1,725 at 16 matched a value the word never held (`again 6342 match 1850`, `again 6467 match 1725`).
  - the change: every row green, no red beyond the base's; `again 8192 match 0` at 4 and at 16.
  - the control: the same two reds; 1,828 and 1,610 matches.
  - the compiled get_held in each kernel: one 32-bit load in the change's and the control's, none before.

## 5. Not verified here

The release tier's object was not disassembled. The guest take ran on the later base, not on this branch's commits;
this branch's own guest evidence is CI's. No timing claim: the aligned read does one page check and translation
instead of four, which is not measured.
