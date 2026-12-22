# px261: the block layer's and the cache's counters

Base: trunk `2056525`. The buffer cache holds 512 buffers of 4 KiB. Whether a large build's disk reads are blocks the
cache held and gave back (so a larger cache would remove them) or blocks read once in small requests (so read-ahead
or merging would) is not known from the counts PAX kept. This change counts, with no change to any request, what
decides it. A sized cache, if the counts support one, is the next change.

## 1. Forbidden, and what was read
No Linux source and no other kernel's or file system's source; nothing copied (docs/SOURCES.md, px261). Nothing here
adds, removes, delays or reorders a request, a wait or a buffer: the counters are words of kernel/block's state
frame, bumped where a request's books are already kept, and the map's frames are taken only under `pax.iomap`.

## 2. Inputs, verified
- Trunk `2056525130374411673916bb14b5c194b3bd59b1`, cloned fresh.
- The pinned wolf 0.2.35 (`cf0c13d`); the static checks used its aarch64-apple-darwin archive, whose digest
  (`240b84d0…`) is the release's.

## 3. What is counted
kernel/README.md, "The block layer's counters", says each line. In short, every read request a driver finishes is
counted once by its path, its size, and its latency; the cache's admissions, take-backs by reason and read-ahead
issued and used are counted where they happen; and with `pax.iomap` each disk's 4 KiB units keep what the disk last
did to them, so a read request is told apart as cold, a re-read of a block read before, or a read of a block written
before, and each repeat says how much turnover the cache had since the block left it.

## 4. Rows, red first
tests/mpx6-ext2-cache gains two boots, `iocount` (with the map) and `iocountoff` (without), on a 1 GiB ext2 disk behind
QEMU's AHCI with a blank second disk, running `churn iocount /mnt /dev/sdb`:

- IOCOUNT-HIST: five raw reads of new ranges (4, 8, 12, 64 and 128 KiB) land one each in the 4k, 8k, 16k, 64k and 128k
  buckets, none elsewhere, 5 requests and 432 sectors of raw I/O;
- IOCOUNT-BOOKS: from start to end, every read request in exactly one size bucket, one path and one latency bucket
  (and, with the map, one request kind; every unit one kind);
- IOCOUNT-REREAD: the same 32 KiB read twice is 8 cold units and then 8 re-read units, in the first reuse bucket;
- IOCOUNT-COLD: a cold 1 MiB file read in 4 KiB reads: its bytes, read-ahead issued equal to used, and its 256 units
  cold;
- IOCOUNT-AFTERWRITE: a 4 MiB file written past the cache and read back: its bytes, 512 to 1,024 units read after their
  write, none cold or re-read, all back within 2,048 admissions;
- IOCOUNT-EVICT: the hand's take-backs equal the five reasons that sum to them;
- IOCOUNT-MAP: the map on with at most 64 frames and nothing untracked; off, no frame and every kind 0.

rows-selftest.py judges canned boots first: right, and with one fault each (the plant's below, a size counted in the
wrong bucket, a take-back with no reason, a read-ahead block used twice, kinds counted with the map off, no lines).

Red at the rows' commit (`5eb00e9`): every IOCOUNT row, "no io-reads line": the kernel printed none.

The control, branch `px261-plant-reread`: the map never records a read. Predicted red, exactly IOCOUNT-REREAD-iocount,
"second read: other-reread +0, want +8"; every other row green.

## 5. The change
- kernel/block: the counters (S_IO, 82 words), B_RA, `io_read` and `io_wrote` with each request's books in `request`
  and `reap`, a reason at each place a key leaves the cache (`io_evict`, `io_handed`), `rehash` counting admissions,
  `unhash` counting read-ahead gone unused, `prefetch` told which blocks are read-ahead; the map (`io_cell`, a word a
  unit in leaf frames under two levels of 512, at most 4,096 frames).
- kernel/ext2: `rprefetch` says which blocks are past the range a call needs.
- kernel/procfs: eleven lines after `io-late` on /proc/pax-cpus.
- kmain_console: `pax.iomap` turns the map on.
- Static rows kept: BLOCK-WORDS (S_IO's span), FS-CENSUS (S_IO's line, the kernel lock's), the CPU inventory's line
  numbers, the memory contexts' fingerprints (their call closures reach the block layer; no class or boundary changed:
  the new code takes no mm word and touches no user memory).

## 6. Decisions
- R-px261-1: the counters are lines of /proc/pax-cpus, not a new /proc entry. Options: a new entry (entries 70 to 72
  are the test build's and other open work numbers new ones), or lines on the file every measurement already reads
  before and after a build. Recommended and implemented: the lines.
- R-px261-2: the map is kept only under `pax.iomap`. Options: always (its frames, up to 16 MiB, would move the free
  count other rows read), or on asking. Recommended and implemented: on asking; every other counter is always on.
- R-px261-3: the map's unit is 4 KiB of the disk, not a volume's block. A 1 KiB-block volume's four blocks share a
  unit, so its re-reads may count high; the measured volumes use 4 KiB blocks.
- R-px261-4: a repeat's reuse is counted in admissions since the unit's buffer left the cache (stamped at the
  take-back, or at the request when no buffer held it), not since its last use: it is what a larger cache would have
  needed to keep it. A block whose last copy was a page of the tree's (file data read once, then dropped there) is
  stamped when its buffer left, earlier than the page did, so its reuse reads high.
- R-px261-5: the counters sit at state words 400 to 481, apart from the words other open work takes.

## 7. Not done
- Any change of size, read-ahead or merging: the counts decide which, next.
- Writes by size or latency (reads only), and the tree's own page cache (its hits are not the buffer cache's).
- The rows on the release tier and under UEFI: they run on every leg the suite is asked for; measured so far on the
  native tier under BIOS, under KVM.

## 8. The counters' own file: /proc/pax-io
/proc/pax-cpus is one page made per read, and its `cpu` lines stop short of the page's end (`more N`). The eleven io-*
lines took 877 bytes there after a 32-file build with sixteen jobs (the page held 3,142 bytes, sixteen `cpu` lines
1,636 of them), and the kernel lock's counters widen every `cpu` line: with both, sixteen processors' lines would not
all fit. So the counters move to a file of their own, entry 71 of kernel/procfs (`PAXIO`, `G_PAXIO` 41; /proc/pax-held
is 70), read-only, every account's to read, in the same `NAME key count ...` form and order. /proc/pax-cpus keeps
`io`, `io-under`, `io-late` and `io-given-up`.
- /proc/pax-io is one page too. Each line is written only when it starts 400 bytes short of the page's end, which the
  longest (334 bytes) fills; the eleven take at most 2,217 bytes with every count at its twenty digits, so all are
  always written (a `more N` line would say otherwise).
- The test build's three entries (/proc/pax-klock, /proc/pax-frames, /proc/pax-diskwait) move to 72 to 74, and its
  gens to 42 to 44; the lock's detail build's /proc/pax-calls moves to 72, its gen to 42. tests/mpx6-smp.d/ledger.patch
  and detail.patch are regenerated, their other files' hunks unchanged.
- churn reads /proc/pax-cpus' `io` lines, then every line of /proc/pax-io, names each file's lines in an
  `iosrc: POINT FILE NAMES` line (`absent` for a kernel without /proc/pax-io), and says /proc/pax-cpus' length, `cpu`
  lines and `more` count in an `iopage:` line. The IOCOUNT rows read the same lines as before.
- Rows, red first: IOCOUNT-SPLIT-iocount and IOCOUNT-SPLIT-iocountoff: at every point /proc/pax-io's lines are the
  eleven, in order, and /proc/pax-cpus prints none of them. Before the move each fails "/proc/pax-io absent". The
  control prints the eleven lines on /proc/pax-cpus as well: exactly the two SPLIT rows fail, "/proc/pax-cpus still
  prints io-reads, ...".
- tests/mpx6-cpus' SMP-ENTER and SMP-TICKS at sixteen processors need every `cpu` line, so they hold the page's room
  for any kernel that carries this beside wider `cpu` lines.
