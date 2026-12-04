# The replay's re-reads (pax#632), written before the change

Base: trunk `6987dd3f`. Since #604, an ext3 mount recovers its journal through one replay that checks the whole
committed log before its first write (notes/ext3-replay.md). Since #645, an ext4 mount does the same through the
extent replay, and both run kernel/journal's `rp_scan`, the copy walk and `rp_apply`. That replay reads the log's
header blocks from the device six times. This change reads them once.

## What the replay reads today

The counts below come from the code at the base.

For a committed log, write:
- H for its header blocks: descriptors, revocation blocks and commits;
- D for its descriptors;
- Rb for its revocation blocks;
- T for its unrevoked tags;
- W for the unrevoked tags whose home is a block kernel/ext2 watches: the superblock's block through the last group
  descriptor block, and inode 8's table block.

With the revocations in one part (fewer than 32,768 records), the replay reads:

| step | reads |
|---|---|
| `rp_end`, the end scan | every header up to the end, and the block that ends the log: H + 1 |
| `rp_walk` W2_COUNT | H |
| `rp_fill`, the part's revocations | H |
| `rp_walk` W2_TARGETS | H |
| the copy walk (`rp_copy_first`, `rp_copy_next`) | H; each descriptor once more, because each call reads its descriptor again (D); each watched copy's data (W) |
| `rp_walk` W2_APPLY | H, and each applied tag's data (T) |

That is **H + 1 + 5H + D + W + T**. Each part past the first adds the fills and walks again.

**The figures #632 measured agree, to within the mount's own reads.**
- **JP-copies' log** is 3,000 transactions, each a descriptor, one tag (the group descriptor block, which is watched)
  and a commit. So H = 6,000, D = W = T = 3,000.
  - The formula gives 45,001.
  - The boot counted 45,074, which leaves 73 reads for everything else the boot's mounts read.
- **JP-recover-time's log** is 23,300 tags in 47 transactions of up to 500, one descriptor each. So H = 94, D = 47,
  W = 0 and T = 23,300.
  - The formula gives 23,912.
  - The boot counted 24,705, which leaves 793. The volume is 4 GiB with a 262,144-block journal, and that journal's
    map is among those reads.

**The re-reads are the five later walks of the headers and the copy walk's second read of each descriptor: 5H + D.**
That is 11 a transaction on both logs.

## The change (kernel/journal)

**The end scan keeps a map of what it read.**
- The map holds one 8-byte word for each log block the scan walks:
  - a descriptor;
  - a tag's home block, with its escape flag;
  - a revocation block, with its count;
  - a commit.
- It is held in frames through a two-level index, taken for the replay. It is given back when the replay ends, is
  refused, or the volume is reset.

**The later steps walk the map instead of the log.** These are the count, the fills, the target check, the copy
walk and the apply. Only three things are read again:
- each revocation block, once a part, for its records;
- each watched copy's data;
- each applied tag's data.

The replay then reads **H + 1 + P·Rb + W + T**, where P is the number of revocation parts.

**Memory.**
- The map is 8 bytes for each log block walked, so never more than the log's own length allows.
- A 262,144-block log's map is 512 frames plus two index frames, held only during the recovery. The revocation set
  already takes 128 frames there.
- When a frame cannot be had, the recovery is refused by name with -ENOMEM, nothing written and the log kept. This is
  a new reason, RP2_MAP, which kernel/ext2's refusal line names.

**Nothing else moves:**
- the checks, their order, the refusals and their reasons;
- the apply's order and its writes;
- the barrier, the FLUSHes, the books and every line.

## Rows, red first

**JP-reads** is a new row in tests/mpx6-journal.d/jr.py. It is XJ-reads with `--fstype ext4`, and it runs in its own
group. It builds JP-copies' log and JP-recover-time's log again, on volumes made as theirs are, and for each:
- **The log walked in Python from the image**, the way the end scan walks it: H, D, Rb, the records, T and W.
- **Two boots:**
  - the logged image, which recovers;
  - e2fsck -fy's replayed copy, with no log to recover, in the same probe.
- **The replay's reads, R:** the difference between the two boots' own `block: vdb: <n> reads` lines.
- **Pass:** R is at most H + 1 + P·Rb + W + T + 256.
  - The 256 covers the recovery's reads outside the walks: the volume read again after the replay's `block.forget`,
    and, on ext4, the mount made again after the recovery.
  - Both boots must mount with 0, and the second must have no recovery line.
- **Printed:** each boot's total, against the legacy replay's on the same log (21,076 for JP-copies and 24,378 for
  JP-recover-time, on ext3), and the per-transaction figure.

**The prediction:**

| log | H + 1, D, W, T | the bound | at the base (trunk's kernel) | at the head |
|---|---|---|---|---|
| copies | 6,001, 3,000, 3,000, 3,000 | 12,001 + 256 | R = 45,001 + k: **FAIL** | R = 12,001 + k: PASS |
| recover-time | 95, 47, 0, 23,300 | 23,395 + 256 | R = 23,912 + k: **FAIL** | R = 23,395 + k: PASS |

- Here k is the recovery's reads outside the walks. The prediction is 0 ≤ k ≤ 256 on both file system types. A k
  outside that range is a failed prediction, kept and explained.
- At the base the base row fails on both logs whatever k is. JP-reads and XJ-reads are therefore red at the rows
  head, and at the head they hold.
- Every other row is unchanged at both heads: JP-*, XJ-*, WX, WXR, J0 to J11, JF, and the ext2 suites.
- **Ext3 boot totals at the head**, if the mount's own reads are as they were at #604's measurement (73 and 793):
  - about 12,074 on JP-copies, against the legacy replay's 21,076;
  - about 24,188 on JP-recover-time, against 24,378.

**One plant: the apply reads each descriptor from the device again.** This is one hunk in the map's apply walk.
- It adds D reads: 3,000 on JP-copies' log, past the bound's 256.
- So the plant reds JP-reads and XJ-reads, and every other row holds.
- On JP-recover-time's log it adds 47, inside the bound unless k is over 209.

## The paired take, read again

JP-recover-time's paired take (PAX_JR_TIME=1) uses the same base arm as #604's: the legacy replay. #604's head read
1.09 there, 36 ms on about 400 ms.
- **Removed:** 517 reads, at the 7.8 µs a read #632 measured, about 4 ms.
- **The new ratio:** about 1.08, predicted in [1.07, 1.09], held under the row's 1.10.
- **The rest of the 36 ms is computation.** This change does not touch it, and #632's split of it (a time printed
  between the check and the apply) stays a follow-up.
