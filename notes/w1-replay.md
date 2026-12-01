# Replay preflight for extent-volume journals (written before the first change)

Base: `85945369`, the bounded-admission change (notes/w1-reservation.md) on trunk `6906a44d`. Today an extent volume
whose journal holds transactions is refused offline at every mount (needs_recovery, or s_start other than 0), and
nothing replays it. This change adds a replay that checks the whole committed log before the first home write,
reached only through a test entry. It also adds the journal-map checks the replay needs and handles sequence numbers
across the 32-bit wrap. Nothing public changes: an `ext4` mount still refuses a journal that holds transactions,
and ext2 and ext3 keep their replay as it is.

## What it adds
- **A test entry**, `ext2.wx_recover(dev, now)`. It takes an extent volume of the 4 KiB profile whose journal holds
  transactions, and still refuses an orphan list, recorded errors and every feature the read-only mount refuses. It
  maps inode 8 with the checks below, runs the preflight, then the apply, then unmounts and mounts the volume again
  read-only from fresh reads, so the superblock and layout are checked anew.
- **The journal map's missing checks.** The read-only mount maps inode 8 into at most 64 runs and refuses holes. The
  entry also bounds the journal at 262144 blocks, refuses two logical ranges on the same physical blocks, and keeps
  the set of inode 8's own index and leaf blocks (depth at most 5) so that no replay target can land on them.
- **The preflight** (kernel/journal, before any home write):
  1. the geometry: s_start inside [s_first, s_maxlen), s_maxlen within the mapped blocks;
  2. a scan of the whole committed prefix, bounded by the ring. Every tag and its 16-byte UUID lie inside their
     descriptor block, and the last tag carries LAST_TAG. Each data block's advance is charged to the walk.
     DELETED and every unknown tag flag are refused by name. A header with the wrong magic, or a sequence other
     than the expected one, ends the log. A malformed record of the expected sequence is refused, and the log is
     kept;
  3. the revocations of the committed prefix go into the bounded table (4096), with each block's count and alignment
     checked. An overflow is refused before any write;
  4. every committed, unrevoked target is checked before the first one is applied:
     - it lies inside the volume;
     - it is not the journal's superblock, a log block or one of inode 8's tree blocks;
     - a logged copy of the superblock's block, a group descriptor block or inode 8's table block may change no
       geometry, feature word, bitmap or table place, and none of inode 8's bytes.
- **The apply.** The device's FLUSH barrier is qualified, then the homes are written, each target's bounds checked
  again. Then come a FLUSH, the empty-log superblock, a FLUSH, the volume superblock with needs_recovery cleared and
  a FLUSH. Any error is EIO with the log kept as found; nothing empties a log after a partial replay.
- **Sequence numbers as ordinals.** Each transaction is counted from s_sequence. The expected on-disk sequence is
  (start + ordinal) mod 2^32, and revocations are ordered by ordinal. The legacy replay keeps its integers, which
  is #418's to fix.

## What it does not do
Open a production replay or write path for `ext4`. Change the ext3 replay: its walk keeps the behaviours this
note's rows find on the base, which belong to their own issue. Replay an orphan-bearing volume as clean. Serve any
block size but 4 KiB.

## Rows, red first
`tests/mpx6-journal --only wxr` (and every full run, after the WX rows) runs `tests/mpx6-journal.d/wxr.py`:
- Each case is a small extent-profile volume made by pinned mke2fs. tools/mkjournal writes its log; a copy is
  replayed by pinned `e2fsck -fy` as the reference.
- The test kernel boots on the case's disk and recovers it. QEMU's request trace records every read, write and
  FLUSH, and wxr.py judges the image against the reference.
- The cut rows run a workload through tests/mpx6-install.d/flushdisk.py. For every durable prefix, they replay the
  disk that prefix leaves, once by PAX and once by pinned `e2fsck -fy`.

The replay oracle is pinned e2fsck. No live Linux replay is claimed.

**The rows head.** The base has no extent replay at all, so the test kernel's adapter does the job in test code. It
maps inode 8 itself, hands the runs to the base's `journal.reset`, `add_run` and `load`, calls the base's
`journal.replay` and, when that returns 0, clears needs_recovery. The guest says this by name (`adapter=base`). The
change replaces the adapter's bodies with `ext2.wx_recover`; no row, expectation or fixture changes.

| Row | Witness | At the rows head |
|---|---|---|
| WX-rp-valid | J4's committed cases (committed; revoked with and without the feature; revoked in its own transaction; revoked and logged again; escaped; a log that wraps the ring) on an extent-mapped journal: the named blocks hold e2fsck -fy's, e2fsck -fn clean after, the log empty | PASS |
| WX-rp-torn | J4's torn commit, never-committed and two-committed-one-open cases, held the same way | PASS |
| WX-rp-empty | an empty log: nothing written | PASS |
| WX-rp-late-bad-tag | a valid first tag, then one past the volume's end: refused with no home write at all, the image unchanged | FAIL: the first target written home before the refusal |
| WX-rp-self | a tag naming a journal log block, the journal superblock or one of inode 8's tree blocks; a journal with two logical ranges on one physical run: each refused before any write | FAIL: written into the journal |
| WX-rp-layout | a logged superblock that grows the volume or adds an unsupported feature; a logged descriptor that moves a bitmap; a logged inode table block that changes inode 8; a journal past 262144 blocks: each refused before any write | FAIL: applied |
| WX-rp-flags-deleted | a tag carrying DELETED: refused by name before any write | FAIL: replayed |
| WX-rp-flags-unknown | a tag carrying an unknown flag (0x10): refused by name before any write | FAIL: replayed |
| WX-rp-flags-uuid-cross | a tag without SAME_UUID whose UUID runs past the descriptor block: refused before any write | FAIL: replayed |
| WX-rp-flags-no-last | a descriptor whose last tag lacks LAST_TAG: refused before any write, the log kept | FAIL: the committed transaction dropped and the log emptied |
| WX-rp-flags-revoke-overflow | 4097 distinct revocations: refused before any write, the log kept | PASS |
| WX-rp-flags-revoke-count | a revocation block whose count is under 16, past the block or not a multiple of 4: refused before any write | PASS |
| WX-rp-wrap | three committed transactions at fffffffe, ffffffff and 00000000: every one replayed as e2fsck -fy's, and the journal superblock's next sequence as e2fsck's | FAIL: the scan ends at the wrap, the third transaction lost |
| WX-rp-wrap-revoke | a block logged at fffffffe and revoked at 00000000, another logged at ffffffff: as e2fsck -fy's | FAIL: the revocation past the wrap is never read |
| WX-rp-EIO | a read of a log block, a home write and the FLUSH after the homes, each failed once by blkdebug at a request the trace confirms: EIO, the log kept; the next fault-free boot replays as e2fsck -fy's | PASS |
| WX-rp-no-flush | a device with no FLUSH: refused before any write, the log kept | PASS |
| WX-cut-commit | admitted transactions, each commit acknowledged by the guest; every durable prefix, replayed by PAX and by e2fsck -fy, keeps each acknowledged transaction's blocks | PASS |
| WX-cut-checkpoint | the same across a checkpoint the log's size forces | PASS |
| WX-cut-replay | a replay cut at every durable prefix of its own writes: the next replay, by PAX and by e2fsck -fy, gives every committed transaction's blocks (so no prefix holds an empty log before the homes are durable) | PASS |
| WX-closed | as before, and no kernel file but the test kernel and the modules defining them names the entry or the preflight's calls | PASS |

Nine rows are red at the rows head and eleven hold. The 25 other WX rows of the bounded-admission change are not part
of this count and stay green at both heads. A fixture or boot that fails makes its row FAIL with the reason, never
PASS. No red is a build or link failure: the adapter compiles at the base, and every FAIL above is the base's own
answer.

An earlier statement of this prediction named four red rows: late-bad-tag, wrap, self and layout. Reading the
base's walk before any row ran showed that list was short. The base replays tags carrying DELETED or unknown flags,
and tags whose UUID crosses the descriptor block. A descriptor without LAST_TAG makes it drop a committed
transaction and empty the log. The revocation past a wrap is lost with the rest of the wrap.

## The journal's map under #609 (two rows, red first)

#609 keeps a journal's runs past trunk's table of 64: the first 85 in the run frame (bytes 0 to 2039), the rest in
frames named through an index. The preflight's overlap check, `rp_overlap`, still read the runs straight from the run
frame, as trunk's layout had them. Past 85 runs it reads the frame's later bytes, which hold this change's own lists
(cleared at the start of each replay, so zero runs), and it compares every pair, O(n²) in runs #609 lets reach about
43,500. No row checked the check past one frame: WX-rp-self's alias case is a journal of two runs. And the test
entry served a volume converted to extents whose journal keeps its block map: the overlap check ran on it before the
extent tree check refused it.

| Row | Witness | Before the fix |
|---|---|---|
| WX-rp-overlap-far | inode 8 at depth 1 in 100 extents, 99 laid out in reverse (none join) and a last one of 10 blocks on the first piece's blocks: refused by name (`two logical ranges of the journal on one physical block`) before any write, the image unchanged | FAIL: runs 85 to 99 read as zeros, the overlap missed, the log replayed |
| WX-rp-indirect | an extent volume whose journal is indirect-mapped (made without extents, the feature set after): refused by name (`the test entry's replay serves an extent-mapped journal only`) before any write, the image unchanged | FAIL: refused, but by the extent tree check's words, after the overlap check ran |

**The fix.** `rp_overlap(v)` is now `footprint_blocks(v) < blocks_mapped(v)`: the footprint's extents summed
against #609's sum of the runs' lengths, both O(pieces), both read through #609's own accessors (`ext_at`,
`run_at`), so no byte of the run frame is read as a run. Before it, the test entry's replay refuses an
indirect-mapped journal by name.

**Why the comparison is exact, for an extent-mapped journal.**
- #609's walk, on an extent-mapped journal, records no tree block: an extent tree's nodes are not inode 8's blocks
  for "is this the journal's", and the indirect-chain step runs only for a block map. Each run is recorded as it
  closes, with `add_run`, then `add_blocks` of its physical range.
- `add_blocks` extends the last extent (a range starting at its end), absorbs a range already inside it, marks the
  footprint unsorted and appends (a range starting below the last extent's end), or appends (a range starting past
  it). Without the mark, every appended extent starts past the one before it ends: sorted and pairwise disjoint.
  With it, `footprint_done` sorts the extents and merges every pair that overlaps or touches.
- So after the walk the extents are the disjoint union of the runs' physical ranges, and `footprint_blocks` is the
  number of distinct physical blocks the runs cover.
- The runs partition the journal's blocks [0, n): `blocks_mapped` is n.
- Hence the footprint falls short exactly when some physical block is covered twice, which is two logical ranges on
  one block (a single run's blocks are consecutive, so it never covers a block twice).
- The two states where the footprint is not that union never reach the replay: a footprint past its own index even
  merged (#609's count refuses the mount first: it is past 87,040 pieces), and a frame that could not be had (the walk
  refuses by name).

**Why an indirect-mapped journal is refused first.** Its footprint also holds its indirect blocks, so the total is
the union of the runs and the tree, and k tree blocks outside the log could hide an overlap of k blocks. The test
entry admits a volume by its extent feature, and a volume converted to extents keeps its journal's block map; before
this change such a journal reached the overlap check and only then met the extent tree check's refusal. Now it is
refused by name before either.

**No shipped mount path changes.** The replay is `wx_replay`, reached only from `open_journal` under kind K_WXREC.
Only `ext2.wx_recover` passes that kind, and only the test kernel, kernel/kmain_journal_wx.lu, calls `wx_recover`.
The change's kernel diff is `rp_overlap` and `footprint_blocks` in kernel/journal and the refusal at the top of
`wx_replay` in kernel/ext2.

## Each refusal for its own reason

A refusal row used to judge only that the log was refused: no write, the image unchanged and a nonzero answer. It
did not check which check refused the log. WX-rp-flags-no-last showed what that misses. Its log had two tags (the
second SAME_UUID), which leaves the zero tail at byte 44, where a zero tag's UUID would run past the block (4076 +
8 + 16 > 4096). The UUID bound refused that log before the walk could reach the block's end and find no LAST_TAG,
so the row held with the LAST_TAG check gone.

Now every refusal case names its reason. A refusal for any other reason is red.
- A preflight reason is kernel/journal's RP2_ name. The test kernel prints it as the `why` fact (rp_book word 6),
  and wxr.py reads the names from journal.lu.
- kernel/ext2's own checks (the journal's map, its size, the logged layout copies, the flush barrier) run outside
  the scan. For those, `why` stays 0 and the guest's log must name the check.

The red-first step for the reason check itself: the commit that adds the check expects NOLAST of the two-block log,
so the row must go red there, refused for CROSS. It did, on its one run at that commit: `no-last: refused for CROSS,
not NOLAST` (facts why=4, r=-22), every other row passing with the reason the table below names. The next commit
names CROSS for that log and adds a one-block case, whose walk runs through the zero tail to byte 4092
(12 + 24 + 24 x 169), where only the end refuses it. Under the nolast plant that case went red as predicted: r=0,
the transaction dropped as uncommitted and the log emptied (two writes, the image changed), refused for none.

A passing case's line names the reason it matched: the RP2 name, or kernel/ext2's words in quotes, so WX-rp-layout's
size case reads apart from its four logged-copy cases.

| Row | Case | Reason |
|---|---|---|
| WX-rp-late-bad-tag | late | RANGE |
| WX-rp-self | self-log, self-jsb, self-node | SELF |
| WX-rp-self | self-alias | ext2: two logical ranges of the journal on one physical block |
| WX-rp-layout | layout-grow, -feature, -bitmap, -inode8 | ext2: a logged copy changes the volume's layout |
| WX-rp-layout | layout-big | ext2: a journal past 262144 blocks |
| WX-rp-flags-deleted | deleted | DELETED |
| WX-rp-flags-unknown | unknown | FLAG |
| WX-rp-flags-uuid-cross | uuid-cross | CROSS |
| WX-rp-flags-no-last | no-last-1 (one tag) | NOLAST |
| WX-rp-flags-no-last | no-last-2 (two tags) | CROSS |
| WX-rp-flags-revoke-overflow | revoke-overflow | REVOKES |
| WX-rp-flags-revoke-count | revoke-count-15, -4100, -18 | REVBLOCK |
| WX-rp-overlap-far | far | ext2: two logical ranges of the journal on one physical block |
| WX-rp-indirect | indirect | ext2: the test entry's replay serves an extent-mapped journal only |
| WX-rp-EIO | eio-read, eio-write, eio-flush | IO |
| WX-rp-no-flush | no-flush | ext2: journal requires a device flush barrier before writes |

Two cases reach a check other than the row's first. WX-rp-self's alias case reaches ext2's overlap check (two runs,
within the first frame), and WX-rp-layout's big case reaches the size bound. In both, the row table above (Rows, red
first) names that check, and the case now asserts it by name.

**How each row is guarded.**
- **By a plant of its own (below), with its reason asserted too:** WX-rp-late-bad-tag (preflight),
  WX-rp-wrap-revoke (wrap), WX-cut-replay and WX-rp-EIO (empty), WX-rp-overlap-far (overlap-frame), WX-rp-indirect
  (indirect), WX-rp-flags-no-last (nolast).
- **By the asserted reason alone:**
  - WX-rp-self;
  - WX-rp-layout;
  - WX-rp-flags-deleted;
  - WX-rp-flags-unknown;
  - WX-rp-flags-uuid-cross;
  - WX-rp-flags-revoke-overflow;
  - WX-rp-flags-revoke-count;
  - WX-rp-no-flush.

  Each was seen red only before the preflight existed. A run now refuses each of their logs for the reason that
  row names, or the row is red.

## Plants, one hunk each on the change
- **preflight:** the target pass before the apply checks no volume bound, so a tag past the volume's end is caught
  only by the apply's own check. WX-rp-late-bad-tag fails, because its first target is written home before the
  refusal. WX-rp-self holds, because the target pass still refuses the journal's own blocks and its tree blocks,
  and the overlap check is ext2's. WX-rp-layout holds, because its checks are a pass of their own.
- **wrap:** the revocation test compares raw sequence numbers, not ordinals. WX-rp-wrap-revoke fails; WX-rp-wrap has
  no revocation and holds.
- **empty:** a call added ahead of the apply writes and flushes the empty-log superblock before the first home write.
  Two rows fail:
  - WX-cut-replay fails on the prefix right after that FLUSH, where the log is empty and no home was written.
  - WX-rp-EIO fails as well. Its failed home write finds the journal superblock already changed, and the fault-free
    boot after has nothing to replay. Its failed FLUSH after the homes comes after the superblock's write. Its
    failed log read is in the preflight, before the apply, and holds.

  The two rows witness one ordering from two sides: the log is emptied only once the homes are durable. A plant
  that breaks that ordering breaks both rows. WX-rp-empty's log is empty, so the apply never runs. The wrap, valid
  and torn rows judge only the final image, which is unchanged. The refusal rows and WX-rp-no-flush stop before the
  apply. The checkpoint path is the writer's and is unchanged, so WX-cut-checkpoint holds.
- **nolast:** rp_tags' end refusal is gone, so a descriptor whose tags end with no LAST_TAG is taken as its tags.
  WX-rp-flags-no-last fails. Its one-block case is no longer refused for NOLAST: the walk takes the zero tail as 170
  tags, the commit block falls among their data blocks, and the transaction is dropped as uncommitted instead of
  refused. Its two-block case holds, refused for CROSS. No other row's log ends with no LAST_TAG.

2026-11-30, before any run of the plants: the empty plant's prediction was corrected. It first named WX-cut-replay
alone, saying the other replay rows judge only the final image. That missed WX-rp-EIO's checks on the journal
superblock and on the order of its writes. The model of the replay walks used to check the plants traced only home
writes, so it never covered this plant. With every request traced, the model gives the two rows above, and it gives
the preflight and wrap plants one row each, as stated. In the same commit, the preflight plant's description was
brought in line with its hunk, which lifts only the volume bound; its predicted row is unchanged.
