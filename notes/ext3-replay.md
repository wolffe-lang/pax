# Replay preflight for ext3 journals (written before the first change)

*Amended 2026-11-30, before any row or change existed. A measurement of Linux's own ext3 logs showed that the
extent path's tables are too small for ordinary logs (see "No table that ordinary use can fill"). JP-big-journal
moves from held to red, because today's mount refuses its 265 runs. JP-revoke-overflow becomes JP-revoke-many. Four
rows are added (JP-runs, JP-errno, JP-copies, JP-layout-wide), and a `jind:LAST` case in JP-self.*

Base: `94f0e9e2`, the extent-journal replay preflight (notes/w1-replay.md). Issue: #604 (and #418 for the sequence
wrap).

## What happens today

An ext3 mount whose journal holds transactions replays it through kernel/journal's `walk` and `replay`. The checks
before the replay cover the journal superblock, not the log. A damaged log is therefore replayed in part, written
into the journal itself, or dropped, as #604's measurements show:
- tags with unknown flags, and tags whose UUID crosses the descriptor block, are replayed;
- a descriptor without LAST_TAG drops its committed transaction and the log is emptied;
- a tag past the volume is refused only after the earlier tags were written home;
- tags naming the journal's own blocks, or the blocks of its map, are written there;
- the 2^32 sequence wrap drops later transactions (#418).

Pinned e2fsck (1.47.0-2.4~exp1ubuntu4.1) and the offline checker fsck.ext2 were measured on the same logs:
- e2fsck replays the malformed ones as they are;
- it drops the transaction without LAST_TAG without a word;
- it writes past the volume;
- it deletes the journal when a tag names inode 8's indirect block;
- it loses a transaction after a revocation block with a bad count;
- fsck.ext2 refuses most of them and writes nothing (#606, #607, #608 record where it does not).

## The change

The ext3 mount runs the extent path's preflight, the same `rp_*` code, before any write:
- the committed prefix is walked whole (its structure, its revocations, every target, the layout copies), with
  sequences counted as ordinals mod 2^32;
- only then come the barrier, the home writes, a FLUSH, the empty log and a FLUSH, and needs_recovery is cleared.

**What it refuses, by name, writing nothing and keeping the log:**
- an unknown tag flag;
- a UUID past its block;
- a descriptor without LAST_TAG;
- a target past the volume, below its first data block, or in the journal or its map (log blocks, the journal
  superblock, inode 8's indirect blocks);
- a revocation block whose count is wrong;
- a logged superblock, descriptor or inode-8 table block that changes the volume's layout.

**DELETED.** A tag marked DELETED is replayed like any other, as e2fsck and fsck.ext2 both replay it. The extent
path, which refused it, now replays it too: one rule for one log format.

**The answer for a damaged log is -EUCLEAN** ("structure needs cleaning"), not -EINVAL. The journal superblock's
refusals keep -EINVAL, and I/O errors keep -EIO. The apply's own target check, reached only if the preflight did
not hold, names what it found instead of "an I/O error".

**A root that is refused this way** stops the boot with lines that say what to do:
- boot the rescue entry, whose fsck.ext2 reports such a log and writes nothing;
- or run e2fsck -fy on it from Linux, which repairs such a log by discarding or overwriting what it holds.

**No table that ordinary use can fill.** A measurement of Linux's own ext3 logs on a 32 GiB volume (each workload
ending in a crash, its log read before any recovery) exceeded every table the extent path's preflight keeps:

| Table | Size | Measured |
|---|---|---|
| distinct revocations | 4096 | 20,201 from one `rm -rf` of 20,000 files |
| runs of the journal | 64 | 67 from mke2fs's default journal at 32 GiB; 265 at 128 GiB |
| the journal's map blocks | 128 | 257 indirect blocks in a 262144-block journal at 4 KiB; about 1028 by the format at 1 KiB |
| logged copies of the watched layout blocks | 256 | 3,003 from 3,000 fsyncs, 3,000 of them of one descriptor block |
| watched layout blocks | 128 | the descriptor blocks of a volume past about 2 TiB at 4 KiB |

The 64-run table is not the preflight's: today's `open_journal` fills it at every mount of a journalled volume and
refuses past it. So **today no mke2fs-made ext3 volume of 32 GiB or more at 4 KiB mounts at all**, clean or not. A
volume installed by PAX is not affected: its 4096-block journal is written first, as one run.

None of these stays a constant:
- **Runs:** kept in frames taken as the mount's walk of the journal fills them, through one index frame. That holds
  87,040 runs, about twice the runs of the largest journal mke2fs makes. A journal fragmented by hand past that is
  refused by name with the count.
- **The journal's own blocks** (log and map together, for the check that no tag names one): kept as sorted physical
  extents. mke2fs puts each map block inline, so the measured journals have 1 to 9 extents.
- **Revocations:** a fixed set of 65,536 slots. A log with more than 32,768 records is replayed in parts, by a hash
  of the home block. A home block's final contents depend only on its own tags and revocations, so the parts are
  independent. Every check still runs before the first write, and no count is refused.
- **Watched layout blocks:** two ranges, the superblock through the last descriptor block, and inode 8's table block.
- **Logged copies of them:** not kept. Each is checked as a second walk of the descriptors meets it.
- **Journal size:** no bound of its own.

**The legacy walk** is removed once no caller is left.

## Rows and the prediction

The rows are in tests/mpx6-journal (JP), on volumes from the pinned `mke2fs -t ext3`, with logs from tools/mkjournal
(which gains `jind:K`, inode 8's K-th indirect block), each through the real ext3 mount. The root's rows are in
tests/mpx6-root and tests/mpx6-fsck.

**Each refusal row asks for all of these:**
- -117 and its named line;
- the image unchanged byte for byte, with no write in QEMU's request trace;
- needs_recovery kept;
- a second mount answering the same;
- a read-only ask answering the same.

**The prediction at the base `94f0e9e2`** (the ext3 path there is today's):

| Row | Witness | At the base |
|---|---|---|
| JP-valid, JP-torn, JP-empty | J4's 13 logs through the mount: e2fsck -fy's blocks, e2fsck -fn clean, the log empty | PASS |
| JP-wrap | three transactions at fffffffe, ffffffff, 00000000: all replayed, next sequence as e2fsck's | FAIL: the third dropped, next sequence 1 |
| JP-wrap-revoke | a block revoked past the wrap: not replayed, as e2fsck | FAIL: the stale block written home |
| JP-deleted | a DELETED tag: replayed as e2fsck -fy | PASS |
| JP-flags-unknown | an unknown tag flag: refused by name | FAIL: replayed |
| JP-flags-uuid-cross | a UUID past its block: refused by name | FAIL: replayed |
| JP-flags-no-last | no LAST_TAG: refused by name, the log kept | FAIL: the transaction dropped, the log emptied |
| JP-late-bad-tag | a good tag, then one past the volume: refused before any write | FAIL: one home write, then -EIO |
| JP-range-low | a tag naming block 0 of a 1 KiB volume: refused | FAIL: block 0 written |
| JP-self | tags naming journal block 9, the journal superblock, `jind:0`, and `jind:LAST` on JP-big-journal's 4 KiB volume: each refused | FAIL: written into the journal (the `jind:LAST` case refused at mount for its runs) |
| JP-revoke-many | 20,201 distinct revocations in one transaction, and 40,000 in three (two parts): replayed as e2fsck | FAIL: refused with -EIO (the 4096 table) |
| JP-revoke-count | revocation counts 15, 4100 and 18: refused by name with -117 | FAIL: -EIO |
| JP-layout | a logged superblock grown by 4096 blocks, an added incompat bit, a moved bitmap, inode 8's map moved: each refused by name before any write | FAIL: applied |
| JP-big-journal | 262144-block journals, 4 GiB at 4 KiB (`-J size=1024`, 257 map blocks, 265 runs) and 1 GiB at 1 KiB (`-J size=256`, about 1028 map blocks), sparse with `lazy_journal_init`, each with a committed log: replayed as e2fsck | FAIL: refused at mount, more than 64 runs |
| JP-runs | a clean, mke2fs-default 32 GiB volume (sparse; 67 runs): mounted, a file written and read back, unmounted clean, e2fsck -fn clean | FAIL: refused at mount, "a journal in more pieces than kernel/journal keeps (64)" |
| JP-copies | a log of 3,000 small transactions, each logging the same descriptor block: replayed as e2fsck | PASS (today's walk keeps no copies) |
| JP-layout-wide | a volume past 2 TiB at 4 KiB (sparse, few inodes; more than 128 descriptor blocks) whose log copies its last descriptor block: replayed | PASS (today's walk watches nothing) |
| JP-EIO | a log read, a home write and the FLUSH after the homes each failed once: -EIO, the log kept, the next boot replays as e2fsck | PASS |
| JP-no-flush | a disk with no FLUSH: refused before any write | PASS |
| JP-cut-replay | the replay cut at each of its durable points: the next replay, by PAX and by e2fsck, gives every block | PASS |
| JP-errno | the descriptor without LAST_TAG through mount(2) and as `/`: 117 and the instruction panic line; a journal superblock refusal (s_start out of the log): 22; a log read error: 5 | FAIL: the first mounts (its transaction dropped), so no 117 and no instruction line; the 22 and the 5 hold |
| JP-root | the descriptor without LAST_TAG on the root, no initramfs: the refusal, `not mounted, -117`, the instruction line, the root panic, the disk unchanged | FAIL: the transaction dropped and the system boots |
| JP-rescue | the same disk from the rescue entry: fsck.ext2 reports it, exit 4, the disk unchanged; then the normal entry still refuses | FAIL: the normal entry boots |
| WX-rp-flags-deleted | the extent path's DELETED tag: replayed as e2fsck -fy (its witness changes from a refusal) | FAIL: refused |

That is seventeen rows red and nine held, three of the held being J4's groups. JP-copies and JP-layout-wide hold
today only because today's walk keeps no tables; they keep the preflight from bringing its tables back. Every red row is red for the reason
given, not for a build or a boot failure. J3, J4, J9, J10, J11, the JF rows, and every WX and WXR row but
WX-rp-flags-deleted stay as they are.

## Plants, one hunk each on the change

- **Upper bound:** the target pass gets no upper bound. JP-late-bad-tag fails.
- **Wrap:** raw sequence numbers in the revocation test. JP-wrap-revoke fails.
- **Indirect:** inode 8's indirect blocks are not added to the list of blocks no tag may name. JP-self fails (its
  `jind:0` case).
- **No LAST_TAG:** a descriptor without one ends at its block's end. JP-flags-no-last fails.
- **Empty first:** the empty log is written before the first home write. JP-cut-replay and JP-EIO fail, the same
  ordering seen from two sides.

Each plant's rows are checked against a model of the walks before any run.
