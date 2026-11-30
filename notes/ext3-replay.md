# Replay preflight for ext3 journals (written before the first change)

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
- more distinct revocations than the replay's table holds;
- a logged superblock, descriptor or inode-8 table block that changes the volume's layout.

**DELETED.** A tag marked DELETED is replayed like any other, as e2fsck and fsck.ext2 both replay it. The extent
path, which refused it, now replays it too: one rule for one log format.

**The answer for a damaged log is -EUCLEAN** ("structure needs cleaning"), not -EINVAL. The journal superblock's
refusals keep -EINVAL, and I/O errors keep -EIO. The apply's own target check, reached only if the preflight did
not hold, names what it found instead of "an I/O error".

**A root that is refused this way** stops the boot with lines that say what to do:
- boot the rescue entry, whose fsck.ext2 reports such a log and writes nothing;
- or run e2fsck -fy on it from Linux, which repairs such a log by discarding or overwriting what it holds.

**The list of blocks no tag may name** (the journal's map) holds every indirect block of the largest journal the
replay admits. A 262144-block journal has 257 at 4 KiB and about 1028 at 1 KiB. The extent path's 128-entry list
would refuse ordinary large ext3 volumes.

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
| JP-self | tags naming journal block 9, the journal superblock, `jind:0`: each refused | FAIL: written into the journal |
| JP-revoke-overflow | more distinct revocations than the table holds: refused by name with -117 | FAIL: refused with -EIO, not by its own line |
| JP-revoke-count | revocation counts 15, 4100 and 18: refused by name with -117 | FAIL: -EIO |
| JP-layout | a logged superblock grown by 4096 blocks, an added incompat bit, a moved bitmap, inode 8's map moved: each refused by name before any write | FAIL: applied |
| JP-big-journal | a 262144-block journal (`mke2fs -J size=1024`) with a committed log: replayed as e2fsck | PASS |
| JP-EIO | a log read, a home write and the FLUSH after the homes each failed once: -EIO, the log kept, the next boot replays as e2fsck | PASS |
| JP-no-flush | a disk with no FLUSH: refused before any write | PASS |
| JP-cut-replay | the replay cut at each of its durable points: the next replay, by PAX and by e2fsck, gives every block | PASS |
| JP-root | the descriptor without LAST_TAG on the root, no initramfs: the refusal, `not mounted, -117`, the instruction line, the root panic, the disk unchanged | FAIL: the transaction dropped and the system boots |
| JP-rescue | the same disk from the rescue entry: fsck.ext2 reports it, exit 4, the disk unchanged; then the normal entry still refuses | FAIL: the normal entry boots |
| WX-rp-flags-deleted | the extent path's DELETED tag: replayed as e2fsck -fy (its witness changes from a refusal) | FAIL: refused |

That is fourteen rows red and eight held, three of the held being J4's groups. Every red row is red for the reason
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
