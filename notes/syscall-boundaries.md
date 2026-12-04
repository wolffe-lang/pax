# Syscall boundaries: traced set-ID exec, checked address lengths, all-or-nothing user copies, bounded values

Base: trunk `6987dd3f`. Issues pax#436, pax#437 and pax#438. This note holds the prediction (written before any
change), the rows, the decisions and the evidence index.

## 1. What is wrong on this trunk, by class

- **A traced exec of a set-ID program is privileged** (pax#436). execve(2) lists "the calling process is being
  ptraced" among the cases in which the set-user-ID and set-group-ID bits are ignored. The exec path consults no
  tracer, so a tracer without privilege keeps control of a program that runs with raised ids. An attach after a
  set-ID exec is already refused (the target is not dumpable and its ids are not the caller's).
- **A source address is written to a length read twice** (pax#437). recvfrom(2) and recvmsg(2) check the
  address buffer against the length the caller gave, then read that length again after the datagram has been
  copied, and write that many bytes. The copy can change the length; on more than one processor so can another
  thread, in every call that returns an address (recvfrom, recvmsg, getsockname, getpeername, accept). Since the
  user-copy helpers check each page again under the space's lock, no byte lands on a page the process may not
  write; the bytes still land past the capacity it gave.
- **The small user-copy helpers move part of a refused range** (pax#437). `put`, `zero`, `get` and `get64` skip
  the bytes of a page that fails its check and move the rest, where `copy_in` and `copy_out` move all or nothing,
  as the module's header says every copy does.
- **Four values from a process halt the kernel** (pax#438). A signal frame placed below a stack pointer too low for
  the red zone, an alternate signal stack whose end passes the top of the address space, a clone3 stack whose end
  does, and a handler address that is not a user address: the kernel's checked arithmetic traps, or the return to
  ring 3 faults, and a trap in a system call path halts the machine instead of answering the process.

## 2. The change

1. The exec ignores the set-ID bits when the thread is traced and its tracer may not trace the raised
   credentials (which tracer may is a real Linux's answer, below); the trace and its exec stop continue.
2. The address calls write at most the capacity they checked, and the full length after it, never reading the
   length again.
3. `put`, `zero`, `get` and `get64` check the whole range once under the lock they hold, then move every byte or
   none; a refused read gives 0. Their callers do not change.
4. The signal frame is refused, and the process ends by SIGSEGV, when the stack pointer leaves no room for the red
   zone, when the alternate stack is not inside the user half, or when the handler is not a user address; clone3
   refuses a stack that does not fit with -EINVAL. Edge shapes follow a real Linux's answers.

## 3. The rows

- `tests/mpx3-user`'s U12: witnesses booted on the console kernel, native and release, BIOS and UEFI. W1
  (recvfrom and recvmsg at four capacities), W0 (a valid handler, the control), W3 to W6 (the four values), the
  clone3 edge shapes, each a child of the witness whose end the parent reports; UACCESS-positive,
  UACCESS-refusal and UACCESS-straddle on a test kernel that calls the helpers directly on pages it owns.
- `tests/mpx5-sudo`'s `sidtrace` session: `user/elf/sid.c`'s traced cases (a user's tracer, a root tracer, with
  and without no_new_privs, and an attach after a set-ID exec), held byte for byte to a real Linux's recording,
  as the `sid` session is.
- The expected answers of W1, W3 to W6 and the clone3 edges are a real Linux's, recorded once from the same
  witnesses booted as a black box under QEMU (`tests/mpx3-user.d/boundaries/linux.txt`).

## 4. Prediction

1. The Linux recording: a user's tracer leaves the ids unraised (effective user 1000) and a root tracer leaves
   them raised (0); the owner's attach after a set-ID exec is refused (EPERM); W3, W4 and W6 end the child by
   SIGSEGV and W5 answers -EINVAL; W1 writes no byte past the capacity given and reports the full length, 16.
2. At the rows' commit, before any fix: W1 red for recvfrom and recvmsg at capacities 1 and 8 (bytes written past
   the capacity), green at 0 and 16; W3, W4, W5 and W6 red, each boot ending in a kernel panic; UACCESS-straddle
   red for all four helpers; the sidtrace session red on the user-traced cases' lines (effective user 0); W0,
   UACCESS-positive, UACCESS-refusal, the attach row and the untraced and no_new_privs controls green.
3. Each fix turns only its own rows green; no other row of mpx3-user, mpx5-sudo or mpx5-trace changes.
4. At the final head every step of the local gauntlet exits 0, native and release, BIOS and UEFI.
5. Each plant (one hunk off the final head) is red by its own row alone.

## 5. The Linux recording, and the prediction revised by it (before any fix)

Linux 6.12.118 (Debian 13's build, the kernel image sha256 `ede9b39e…`), one processor under QEMU with KVM, the
witnesses and sid as its programs (`tests/mpx3-user.d/boundaries/record-linux.sh`; `linux.txt` beside it and
`tests/mpx5-sudo.d/linux/sidtrace.txt` are what it said). Where it differs from §4's item 1:

- **W1:** Linux too reads the length again after the datagram has landed: at capacities 1 and 8 it writes the
  sixteen bytes of the address past the capacity first given (`bounded 0`), as PAX does. Where the address cannot
  be written (capacity 0, a read-only page) its call answers -EFAULT (`result -14`); PAX's answers 4, the bytes
  dropped unseen. So change 2 of §2 becomes: the address calls read the length when they write, as Linux's do, and
  answer -EFAULT when the bytes they would write are not writable.
- **clone3:** Linux refuses with -EINVAL not only a stack whose end passes the top (W5) but a size with no stack
  (W5-nostack) and a stack with no size (W5-nosize). PAX makes a child for both.
- **A traced set-ID exec:** under PTRACE_TRACEME the bits are ignored whoever the tracer is, root included; under
  PTRACE_SEIZE made before the exec they are ignored for a tracer without privilege (a user's seize of its own child
  is refused there in the first place, the child not dumpable once its ids were set) and honoured for root's. Where
  the bits were ignored for a trace, AT_SECURE is still 1 (with no_new_privs it is 0). So change 1 of §2 becomes:
  the bits are ignored when the thread is traced, unless the trace was made by PTRACE_ATTACH or PTRACE_SEIZE from a
  privileged caller; and AT_SECURE is reckoned from the ids the bits would have given.

Revised prediction for the rows' take, before any fix:

1. U12, both tiers and both firmwares: W1-recvfrom and W1-recvmsg red at capacity 0 alone (`result 4`, where Linux
   says -14); W3, W4, W5 and W6 red, each boot ending in a kernel panic; W5-nostack and W5-nosize red (status
   25088, a child made, where Linux says 5632); UACCESS-straddle red; W0, W5-control, UACCESS-positive and
   UACCESS-refusal green; the judges' selftest and the census green.
2. mpx5-sudo, native, both firmwares: S1 red on the sidtrace session; traced-exec-setid and traced-exec-setid-root
   red (effective user 0, where Linux keeps 1000); traced-exec-setid-nnp, seized-exec-setid and attach-after-setid
   green; every other row as before (P1 says SKIP by name: no container sides in this take).
