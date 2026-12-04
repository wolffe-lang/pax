# The file system's call-scoped words, each processor's (written before the first change)

Base: trunk `27589292` (the extent journal's replay preflight merged). This is the step before any of the file
system runs off the kernel lock. No path leaves the lock, no lock word is added, and nothing a call does changes.
Nothing here is a timing claim.

## Why
The file system (kernel/tree, files, volume, ext2, journal, block, pty, console and the disk drivers) runs under the
one kernel lock and locks nothing itself. Most of what it keeps is shared state the lock guards: the tree's inodes,
the buffer cache, a volume's records. A few words are different. They belong to one call, from its first write to
its last read, and were global only because one call ran at a time: the path a call copies in, a driver's selected
disk. Once two calls run at once these are a race whatever lock guards the rest. So they become each call's or each
processor's own first, while the kernel lock still makes the change invisible.

## What moved
Eleven rows, 26 items:

| row | items | now |
|---|---|---|
| F9 | `pax_kbuf` (boot/user.S, 8 KiB) and its accessors | 8 KiB for each processor; `raw()` adds `percpu.index() × 8192`; no caller changes |
| F10 | files' `fdl_area`, `fdl_fd`, `fdl_last` | scratch FDL_AREA, FDL_FD, FDL_LAST |
| E5 | ext2's `V_SPAN_BLK`, `V_SPAN_VA` (a volume's memo of the last `wspan`) | gone: `wrote(v, blk, dst)` is given the address `wspan` returned, through kernel/volume, by kernel/tree's two callers and kernel/fstab's two |
| E7 | ext2's name scratch (256 bytes) and the probed label (16 bytes) in its frame | scratch NAME and LABEL |
| B5 | block's request record (8 words of its frame) | scratch REQ |
| B6 | block's `S_BOUNCE`, `S_BLIST` | scratch BOUNCE, BLIST: each processor's frames taken at its first raw I/O, as the one set was |
| B10a | the partition reader's `S_CUR`, `S_WB`, `S_WN`, `S_AELBA`, `S_AEND`, `S_AERR` and its sector frame `S_SCR` | scratch PT_*; the sector frame became each disk's (`S_SCRS`, row B10b, with the disk's table words): eight frames taken at `start`, under its refusal as before, so no rescan takes a frame and none can fail for want of one |
| B11 | `/proc/partitions`' sink, `S_SK_*` | scratch SK_* |
| D1 | vblk's `state` (the selected disk) | scratch VBLK |
| D2 | virtio's `selected` (the selected device's transport words) | scratch VIRTIO; 0 is still the network device's, and an interrupt handler still puts back what it found |
| D3 | nvme's `cur` (the selected controller) | scratch NVME |

Each disk's table results (block's `S_PT_*`, `H_P`, `H_B`, `HX_*`) are a disk's state, not a call's: they stay
shared, row B10b.

**kernel/scratch** gives each of kernel/smp's MAX (64) processors 1 KiB of boot/tree.S's `pax_scratch`, indexed by
`percpu.index()`: `word(k)`, `put_word(k, v)` and `addr(k)`. It imports kernel/percpu alone, so every module above can
use it. Its CPUS repeats kernel/smp's MAX, since a module `const` cannot be initialised from another module's.
`percpu.index()` is good from `interrupts.start` on (it sets the boot processor's GS base), and every kernel calls
that before its first file-system or driver call.

**A call stays on its processor** from its scratch's first write to its last read. A call that waits runs again
from its start, and a stopped call's continuation runs its system call again (kernel/user's `serve`).

## Cost
- `.bss` grows by 576 KiB: 504 KiB for the other 63 processors' `pax_kbuf`, 64 KiB of `pax_scratch`.
- The frames free at boot fall by 151: the `.bss`'s 144, and seven sector frames more (one a disk, eight in all,
  where there was one). The tree's cap (half the free frames) falls by about 75.
- No row reads either. No test pins a free-frame total or the image's size: the tour's image line is a pattern,
  mpx4-net's 66 frames are its driver's own, mpx3-tree and mpx6-smp compare frames before and after, and each literal
  total is a selftest's input or a `~` line no comparison reads. The smallest guest is mpx6-bootlog's N1 (BIOS,
  64 MiB).
- Each access is a GS-relative load more.

## The row: FS-CENSUS
tests/mpx6-smp.d/fs-census.py, static, gated in tests/mpx6-smp beside MM-CENSUS. An item is a module var, an
`extern "c" let` table, a word constant in the word position of a module's accessor family, a constant added to a
module's frame address, a whole buffer reached through its own accessors, or a word of kernel/scratch.
notes/fs-census.tsv gives each its row and guard: `klock`, `call` or `cpu`.
- (a) every item has exactly one line, and every line names an item still there;
- (b) a `cpu` table is reached only through a function that indexes it by `percpu.index()`, and its reservation is
  for kernel/smp's MAX processors, as kernel/scratch's CPUS is;
- (c) no `call` item is still global;
- (d) no `klock` item is reached from the calls kernel/user's `mem_call` makes between `klock.give_for_call()` and
  `klock.take_after_call()`, but through the three record paths its fallback keeps under the lock.

It was red before the first move on exactly the 26 items, in (c) alone, and is green at the end. `--table .`
regenerates the table, carrying each item's row, guard and note; a new item gets `?` and `klock` until someone gives
it a row.

## Plants
Each is one hunk on the final head, on its own branch, red at its clause alone:
- a new module var in kernel/tree with no line: (a);
- files' `raw()` without the processor's offset: (b);
- virtio's `selected` back as a module var, its table line still `call`: (c);
- a call to kernel/tree between the give and the take in `mem_call`: (d).

## What this does not make safe
1. Nothing leaves the kernel lock. Every other invariant of the file system still rests on it: counts, references,
   scans and claims, buffer addresses, eviction stamps, multi-step changes, wake-ups and interrupt-side console work.
2. A call that may one day sleep and resume on another processor must move its words to the thread or fill them
   again. FS-CENSUS cannot see a migration.
3. Interleaving on one processor is untouched. A kernel thread switched out mid-request shares its processor's words
   with the call that runs next there, as it shared the global ones before.
4. A disk's queues, slots and rings, a device's transport words, the device table and the buffer cache stay shared.
   Two processors' requests to one disk still race on its queue once a path runs off the lock; the per-processor
   record only keeps them from sharing a record.
5. Call-scoped state left for later: the journal's scratch and escape frames (one volume's, for that volume's lock)
   and exec's `pax_argbuf`. files' `mouse_buf`, ext2's `mounting` and kernel/user's SIGBUS note moved after (below).
6. The checker's blind spots: an address computed outside its patterns, a word index passed as a parameter, a call by
   address.

## After: the rest of the one-call words (written before the change)
Three more words belonged to one call and were one set every processor shared. Each is now the calling processor's,
a word of kernel/scratch:

| row | item | what it is | now |
|---|---|---|---|
| F12 | files' `mouse_buf` | /dev/mouse0's read scratch, a frame taken at the first read | scratch MOUSE: each processor's frame, taken at its first read there |
| E6 | ext2's `mounting` | the device a mount names in its refusal lines, written by `mount_claimed` | scratch MOUNT |
| U1 | kernel/user's `pax_syscall_state` word 7 | set by `fault_in` when the fault was a mapping's page past its file's end, read and cleared by `kill` in the same fault (SIGBUS, not SIGSEGV) | scratch BUS |

FS-CENSUS names U1 by itself: a word of a module outside the file system can be an item one by one (`OUTSIDE`),
and no other word of kernel/user becomes one. The row was red first on exactly these three, marked one call's.

**What stays, and why:**
- the journal's scratch and escape frames: one volume's, so the volume's word (later) guards them;
- kernel/log's line and kmsg's staging: written with IF clear or under the console's lock word, which is their guard,
  and written before the boot processor's GS base is set, where `percpu.index()` cannot be read;
- `pax_execbuf`: kernel/user's `exec` from a kernel thread, and kernel threads run on CPU 0 alone;
- `pax_argbuf`: one execve's, but 68 KiB a processor would be 4.25 MiB of `.bss`; it needs a stage of the thread's or
  a mapped window once exec leaves the lock;
- `pax_syscall_state`'s other words: a tick counter, boot facts, the last exit's status, the epoch; none is one call's.

**Nothing a call does changed.** Each word is read where it was written, in the same call: on one processor exactly
as before, and with every call whole on one processor under the kernel lock, at more than one too. Two paths already
read a value that is not theirs, and still do, differently:
- a refusal line from `remount`, `unmount` or `wx_recover` (none of which writes the device) names the last device this
  processor mounted, where it named the last device any processor mounted;
- the mouse read's frame, when `frames.alloc` fails, is still the HHDM's base (no frame): kept as it was.

**Cost:** three words of each processor's scratch (68 of 128 used); a frame for the mouse read on each processor that
reads /dev/mouse0, where there was one.
