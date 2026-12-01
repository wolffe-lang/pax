# Replay preflight for ext3 journals (written before the first change)

*Amended 2026-11-30, before any row or change existed. A measurement of Linux's own ext3 logs showed that the
extent path's tables are too small for ordinary logs (see "No table that ordinary use can fill"). JP-big-journal
moves from held to red, because today's mount refuses its 265 runs. JP-revoke-overflow becomes JP-revoke-many. Four
rows are added (JP-runs, JP-errno, JP-copies, JP-layout-wide), and a `jind:LAST` case in JP-self.*

*Amended 2026-12-01, before any row or change existed. #609 merged first (pax#613), and the base moved to it.*
- *#609 took the run table and the journal's own blocks: runs in frames through an index, and the footprint. It also
  took the rows JP-runs and JP-big-journal, as clean mounts, and JP-layout, as its static check of the run frame.*
- *So JP-runs leaves this list: it is trunk's, and it is green.*
- *This change's other two rows take new names, because trunk's names are taken:*
  - *JP-layout becomes JP-layout-logged;*
  - *JP-big-journal becomes JP-big-journal-log, its 1 KiB journal with a committed log. The 4 KiB case's committed log
    is trunk's JP-runs-lookup.*
- *JP-big-journal-log moves from red to held, since the mount now takes its runs.*
- *JP-self's `jind:LAST` case is now written into the journal's map like the other three, not refused at mount.*

*Amended again 2026-12-01, before any row or change existed. Two rows the contract names were missing from this list.*
- *JP-revoke-parts is added. Its replay runs in two parts, so the base's 4096 table answers it with -EIO: red.*
- *JP-recover-time is added as a timed measurement row.*
  - *It compares this change's recovery mount with the legacy replay's on the same image. At the base the mount is the
    legacy replay, so the row has no red of its own there, and it is judged only at the head, on a block kept for
    timed work.*
  - *A row never seen red is not a gate. So it gets two ways to fail: a sixth plant that slows the apply, and a
    self-check of its judge on made-up times.*

*Amended 2026-12-01, after the first red take of the rows and before any change. That take read every row as
predicted but one: JP-empty was red at the base, `j4-Z: the journal's next sequence 0x1, e2fsck's 0x2`. Its other
checks held: the blocks, e2fsck -fn clean, the log empty, needs_recovery cleared, every mount 0.*
- *Why the base differs. Its mount writes nothing to the journal when the log is empty: `replay` returns at once
  when s_start is 0 (kernel/journal/journal.lu), so s_sequence stays 1. The extent path does the same: WX-rp-empty,
  the same case, holds "nothing written" at the base.*
- *Why e2fsck differs. e2fsck -fy, recovering the same image (needs_recovery set, s_start 0), starts the next
  transaction one past the superblock's sequence even when the log is empty. Its reference image read 0x2.*
- *Why the row saw it. The rows judged the next sequence on every replayed case through one shared check. This
  table names the sequence only for JP-wrap.*
- *The rule this change keeps is the base's and the extent path's: an empty log writes nothing to the journal, and
  the next transaction starts at s_sequence. That is a named difference from e2fsck -fy.*
  - *Corrected the same day: an earlier wording said Linux also moves one past. No allowed source says so. The
    kernel's journal documentation (Documentation/filesystems/ext4/journal.rst) gives s_sequence as the first commit
    ID expected in the log, and says only that s_start 0 does not by itself mean the journal is clean. It does not
    say what a mount does to s_sequence when the log is empty, and no Linux source is read. What Linux's mount does
    here is unmeasured.*
  - *Decided, not measured (amended 2026-12-01): the rule stands as written, a deliberate difference from e2fsck -fy,
    and Linux's own behaviour here is not measured. No black-box boot of Linux on JP-empty's image is made for it.
    The rule rests on the commit order below, not on agreement with another implementation.*
  - *It is safe for PAX's own logs because of the commit order. On an empty log a commit writes the superblock with
    s_start set first, then the descriptors and logged blocks, then a FLUSH, then the commit block. A durable commit
    block therefore means a durable s_start.*
  - *So an empty log on the disk never holds a durable commit block of s_sequence, and reusing s_sequence cannot
    make an old commit read as the next transaction's.*
- *The rows' witness now says both cases. Where the log held a transaction, the next sequence must be e2fsck's.
  Where it was empty, the journal superblock must be byte for byte as it was. JP-valid, JP-torn and JP-empty's
  table row says so below.*
- *The prediction does not move: JP-empty PASS at the base, since the base writes nothing there. The split stays 16
  red and 10 held.*

*Amended 2026-12-01, after the first take's timed part and before any change: how JP-recover-time measures.*
- *What the take saw. Five boots of the same logged image read 0.55 to 3.46 s on BIOS and 0.93 to 3.74 s on UEFI,
  the first the slowest on both. A 10% judge against a median of that would flap.*
- *The likely cause. The row's boots reach the case volume through QEMU's own drive, which syncs the image on the
  host at each guest FLUSH. The replay FLUSHes inside the timed mount, so the host's disk, shared with other jobs,
  sits inside the figure.*
- *So the row now measures this way:*
  - *Each timed boot runs on a fresh copy of the logged image, fsynced on the host before QEMU starts. QEMU is told
    to ignore the guest's FLUSHes for these boots (`cache=unsafe`). The guest still issues them; the host's disk is
    simply not what the row measures. The option is this row's alone.*
  - *One warm-up boot per firmware is discarded, then nine timed boots follow.*
  - *The figure is the minimum of the nine, since outside load only ever adds time. The median and the maximum are
    printed beside it.*
  - *A figure is usable only when the median is within 5% of the minimum. An unusable figure is never judged and
    never committed.*
  - *The legacy baseline is committed only after two measuring takes, at different times, give minima within 3% of
    each other. It takes the larger of the two.*
  - *At the head, the head's usable figure must be within 10% of that baseline.*
- *A measuring take also runs nine boots with the host's sync kept, interleaved with the nine above. It prints both
  spreads, so the cause is measured rather than inferred.*
- *Each timed boot also prints the host's load average and the I/O on the disk under the lane's directory, from
  /proc/diskstats before and after. Outside load is then a recorded fact.*
- *The judge's self-check gains the new cases: a figure within 10%, at 10%, past 10%, a figure too noisy to judge, a
  boot with no time, and no baseline.*
- *Nothing else moves. JP-recover-time stays outside the split, and the Slow plant still fails it: 23 s against
  about 1 s.*

*Amended 2026-12-01, after r604v1 and before any take that uses it: JP-recover-time is a paired take.*
- *The committed baseline goes. Each timed take boots the legacy replay (the base's kernel) and the change (the
  head's) alternately, in one take, so whatever moves the host's level moves both arms. No legacy time is committed,
  and no two takes need to agree.*
- *The take, per firmware:*
  - *one warm-up boot of each kernel, discarded;*
  - *then fifteen boots of each with QEMU ignoring the guest's FLUSHes, as before, each on a fresh copy fsynced
    first, in the order base, head, head, base, repeated (the thirtieth boot ends base, head), so a drift through
    the take falls on both arms alike.*
  - *The sets that kept the host's sync are dropped: three takes have shown the cause.*
- *The figure is the head's median over the base's median. Past 1.10 it is red; at 1.10 it holds. It is the median,
  not the minimum: across the three takes a single boot set a minimum, and the median of fifteen moves less.*
- *Each arm must be usable on its own: its median within 6.5% of its minimum, and its other CPUs' busy share at most
  10% on average, none unknown. The idle checks at the take's start and end stay.*
- *The base kernel is built from the base commit, in a second checkout, by that checkout's own tools/build-kernel,
  onto a jr disk made with this tree's probe and archive. Only the kernel differs between the arms.*
- *Each boot shows which kernel ran. kernel/identity prints `kernel: <commit> sha256 <digest>` at every boot,
  measured from the file the loader read. The take prints each arm's digest, and the judge refuses an arm when any
  of its boots carries another digest, or none.*
- *What the row can and cannot tell. These figures come from resampling the three takes' 54 boots, with each set's
  effect shared by both arms:*
  - *A head as fast as the legacy replay reads red less than once in 10,000 takes; one 5% slower about 3 times in
    10,000.*
  - *A head truly 8% slower reads red about 6% of the time, though it is inside the line.*
  - *A head truly 12% slower reads green about 6% of the time, though it is past the line. One 15% slower reads
    green less than once in 1,000.*
  - *So the row tells a head well inside 10% from one well past it. It is not sharp within about 3% of the line.*
  - *An arm misses the usable line about 3.6% of the time by the model. The A/A take's own boots put it nearer 6%
    (two of its four arms came within half a point of the line), so about one take in five or six has an arm that
    is not usable, and is retaken under a new name. That costs a take; it is not a false red.*
- *The model assumes that two kernels alternated in one set share its effect. Before any judged take, an A/A take
  checks that: the base kernel in both arms, with its prediction written first.*
  - *By the model, an A/A ratio falls within 2% of 1 about nine times in ten on one firmware (four in five on both
    together), and within 3% about 98 times in 100 (96 on both).*
  - *The A/A take held: 1.0011 on BIOS and 1.0009 on UEFI, every boot on the one kernel. Its boots, resampled the
    same way, leave the false-red and blind-spot figures above where they were.*
- *The Slow plant is taken the same way, the base against the plant. It is red by far.*
- *The judge's self-check moves with it. Held: a head inside 10%, at 10%, faster than the base, and the A/A. Red: a
  head past 10%; an arm too noisy; a boot with no time; an arm short of fifteen; the pool busy or unknown; a boot of
  either arm on the other arm's kernel; a boot with no kernel line.*
- *Out of jr.py: the committed numbers, their one-boot and nine-boot judges, and the measuring path with its sync
  sets. An untimed run still boots the row once and prints the time, judging nothing.*

*Amended 2026-12-01, after r604v1: the level does not follow the pool, and the minimum is not a stable figure.*
- *What r604v1 showed. Its own checks found the pool idle at its start and end (load 1.02 at the start), and the
  other blocks' CPUs ran 2.9% to 6.3% busy. Both nosync sets were usable (spreads 3.3% and 5.6%), and BASE-PRED held.*
  - *Its BIOS minimum, 400,135 µs, sits with r604u1's 401,943 µs and 3.6% above r604t1's 386,245 µs, both of
    those taken on the same kernel. Its UEFI minimum, 376,134 µs, sits 1.0% above r604t1's and 3.6% below r604u1's.*
- *So the reading in the amendment below, that another lane's work moved the level by about 4%, is withdrawn. Two
  idle takes differ by as much.*
- *What the three takes (54 nosync boots, six sets of nine) do show:*
  - *Set means differ by more than the boots inside a set do. The spread between sets is about 1.6% (as a standard
    deviation) on both firmwares, against 2.5% to 2.9% inside a set. A permutation test of the set means gives
    p = 0.02 (BIOS) and 0.04 (UEFI).*
  - *The minima's own range (4.1% BIOS, 4.7% UEFI) is not beyond chance (p = 0.18 and 0.11). Most of a minimum's
    swing from take to take is the minimum of nine's own noise.*
  - *A single boot can set a minimum: r604v1's BIOS warm-up, which is discarded, was 4.1% under every timed boot of
    its set.*
  - *Neither the load nor the other CPUs' share follows the times. Inside a set they correlate between -0.48 and
    +0.62, with no constant sign. The load rising inside a take (1.02 to 2.17 in r604v1) is the take's own work.*
- *What this does to a committed baseline. At that spread between sets, two baseline takes agree within 3% only about
  three times in four. And a number committed now is judged against a head measured later, on whatever the host has
  become by then.*
- *Nothing is committed from r604v1. The idle checks stay: they cost nothing and keep a loaded pool out of the
  record. How JP-recover-time is judged is reopened, and this note is amended with the method chosen before the
  take that uses it.*

*Amended 2026-12-01, after r604u1 and before any other timed take: an idle pool, checked by the take itself.*
- *What r604u1 showed. Its launch did not wait for an idle pool: another lane's card was building and measuring on
  another block.*
  - *Its load ran 1.77 to 2.9, against r604t1's 1.23 to 1.95 on an idle pool.*
  - *Within the take its nosync sets held together (spreads 3.3% and 4.1%, CVs 2.2% and 2.1%), and BASE-PRED held.*
  - *But the minimum itself moved, on the same kernel (the legacy replay): BIOS 386,245 µs idle against 401,943 µs
    loaded (+4.1%); UEFI 372,409 µs against 390,073 µs (+4.7%).*
- *So another lane's work moves the figure's level by about 4%. That is more than the 3% agreement line, and close to
  half the judge's 10%.*
  - *Within one take the nosync times barely follow the load, which is why r604t1's reading was right inside a take.
    Across takes they do follow it.*
  - *The likely route is the shared host, not this block's disk: the other lane's CPUs take the package's clock and
    memory bandwidth. The take measures it from now on rather than infer it.*
- *So every timed take, the baseline's and the head's judged ones, the Slow plant's among them, checks idleness
  itself as a recorded precondition:*
  - *At its start, holding its own block's three locks, no other block's lock file is held. It reads /proc/locks,
    taking nothing. The 1-minute load must also be under 1.5. Otherwise it refuses before any boot, and nothing is
    measured.*
  - *At its end, the same lock check. A lock taken while it ran marks the take not usable.*
  - *During it, each timed boot's JR-HOST also gives the other blocks' CPUs' busy share (/proc/stat, the CPUs
    outside the take's own). A nosync set whose mean there passes 10% is not usable.*
- *r604u1 does not stand as a baseline take. It is kept as the evidence for this rule. Both baseline takes are new
  names (r604v1, r604v2) on a pool their own checks find idle. Neither r604t1 nor r604u1 is committed.*

*Amended 2026-12-01, after the first measuring take (r604t1) and before any other: the usable line.*
- *What r604t1 showed. The take had all three blocks free, its own load 1.2 to 1.95, and nine boots a set.*
  - *The cause is shown. Each sync set's minimum sat 42 to 52 ms above its nosync set's. The sync sets spread to
    65.6% (BIOS), their slow boots matching the disk's busy time.*
  - *The nosync sets spread 3.5% (BIOS) and 5.1% (UEFI), median over minimum. UEFI's 5.1% failed the 5% line, so
    nothing was committed.*
- *What the nosync residue is not.*
  - *It does not follow the disk: each nosync time against its boot's disk busy time correlates at -0.47 (BIOS) and
    -0.46 (UEFI).*
  - *The one large write inside a nosync window, about 97 MiB in boot 4 of each leg, is the reference copy's dirty
    pages written back 30 s after it was made, and boot 4 was BIOS's fastest.*
  - *Pooled, the eighteen times have a CV of 2.9%. That is the QEMU and KVM side of 46,600 requests, not the disk.*
- *The 5% line was tighter than the judge needs. The judge is 10% on the minimum of nine.*
  - *Resampling the eighteen boots 200,000 times gave no false red at all. The 99.9th percentile of one take's
    minimum over another's was 1.051.*
  - *Modelling the noise as normal, a false red stays under 1 in 100 up to a CV of about 4.3%. Nine boots at that
    CV give a median about 6.5% over their minimum.*
  - *The 5% line, by contrast, turned away 28% of takes with today's noise. 6.5% turns away 7%.*
- *So a figure is usable when the median of its nine boots is within 6.5% of their minimum.*
  - *Said plainly: this line was moved after r604t1's UEFI set read 5.1% against the old 5% line. It is not the gate
    fitted to that result.*
    - *What sets the line is the judge's false-red rate on the head, under 1 in 100, from the measured noise and
      the nine-boot minimum. It is not whether any take passes.*
    - *The 5% was a guess made before any noise was measured, and it rejected 28% of takes the judge would have
      read correctly.*
    - *r604t1 is not used as a baseline; its figures are not committed.*
    - *The takes that may set the baseline are new ones (r604u1, r604u2), judged against this line, which is fixed
      before them.*
    - *If they show more noise than r604t1, the line does not move again for them. A take that misses it is not
      usable, and the paired design comes next.*
  - *Two takes must still agree within 3%; resampling puts a chance disagreement at about 1 in 22.*
  - *Each copy the row makes is fsynced before QEMU starts, the reference too, so no writeback of the row's own
    files falls inside a window.*
- *The judge's self-check moves with the line. Its noisy case now has a median 7% over the minimum.*

*Amended 2026-12-01, after the second red take (r604b held) and before any change: one more WXR row moves.*
- *What was missed. This change's revocation set has 65,536 slots and takes a larger log in parts, so no count is
  refused. It belongs to the one replay both paths run. So the extent path stops refusing past 4096 revocations,
  just as it stops refusing DELETED.*
- *WX-rp-flags-revoke-overflow is therefore no longer a refusal. Its log was 4097 distinct revocations, the "table
  holds" case of notes/w1-replay.md. It is now replayed as e2fsck -fy replays it.*
  - *One of its tags is now a block those revocations name, so the row reads a revocation honoured across the old
    table's size, not only a log replayed.*
  - *The rest of the witness: e2fsck -fn clean after, the log empty.*
  - *At the base it is FAIL: refused by the 4096 table.*
- *So the split is seventeen red and ten held. The rows head carries the row's new witness, and its red reading at
  the base is taken before the change.*
- *The extent test entry's own bound, a journal past 262144 blocks (one of WX-rp-layout's cases), is kernel/ext2's
  check of that entry, not one of the replay's tables. It stays, and WX-rp-layout with it.*

Base: `9d6abaa2`, the extent-journal replay preflight (notes/w1-replay.md) on the extent admission change
(notes/w1-reservation.md), on trunk `c104afd1` with #609's runs (notes/ext3-runs.md). The first prediction's base was `94f0e9e2`, the same preflight before #609. Issue: #604
(and #418 for the sequence wrap).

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
| runs of the journal | 64 (87,040 since #609) | 67 from mke2fs's default journal at 32 GiB; 265 at 128 GiB |
| the journal's map blocks | 128 | 257 indirect blocks in a 262144-block journal at 4 KiB; about 1028 by the format at 1 KiB |
| logged copies of the watched layout blocks | 256 | 3,003 from 3,000 fsyncs, 3,000 of them of one descriptor block |
| watched layout blocks | 128 | the descriptor blocks of a volume past about 2 TiB at 4 KiB |

The 64-run table was not the preflight's: `open_journal` filled it at every mount of a journalled volume and refused
past it, so no mke2fs-made ext3 volume of 32 GiB or more at 4 KiB mounted at all. **#609 removed that limit before this
change:** trunk's JP-runs and JP-big-journal mount such volumes clean. A volume installed by PAX was never affected: its
4096-block journal is written first, as one run.

None of these stays a constant:
- **Runs:** done by #609. They are kept in frames taken as the mount's walk of the journal fills them, through one
  index frame. That holds 87,040 pieces (runs and footprint extents together), about twice the runs of the largest
  journal mke2fs makes. A journal fragmented by hand past that is refused by name with the count.
- **The journal's own blocks** (log and map together, for the check that no tag names one): done by #609 as its
  footprint, sorted physical extents that `journal.holds` reads. The extent preflight's target check already asks it.
  This change makes the ext3 path ask it too. mke2fs puts each map block inline, so the measured journals have 1 to 9
  extents.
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

**The prediction at the base `9d6abaa2`.** The ext3 path there is the one before this change, with #609's runs and
footprint. The first prediction's column was for `94f0e9e2`; where the two differ, the row says so.

| Row | Witness | At the base |
|---|---|---|
| JP-valid, JP-torn, JP-empty | J4's 13 logs through the mount: e2fsck -fy's blocks, e2fsck -fn clean, the log empty; the next sequence e2fsck's where the log held a transaction, the journal superblock as it was where it was empty (JP-empty's Z) | PASS |
| JP-wrap | three transactions at fffffffe, ffffffff, 00000000: all replayed, next sequence as e2fsck's | FAIL: the third dropped, next sequence 1 |
| JP-wrap-revoke | a block revoked past the wrap: not replayed, as e2fsck | FAIL: the stale block written home |
| JP-deleted | a DELETED tag: replayed as e2fsck -fy | PASS |
| JP-flags-unknown | an unknown tag flag: refused by name | FAIL: replayed |
| JP-flags-uuid-cross | a UUID past its block: refused by name | FAIL: replayed |
| JP-flags-no-last | no LAST_TAG: refused by name, the log kept | FAIL: the transaction dropped, the log emptied |
| JP-late-bad-tag | a good tag, then one past the volume: refused before any write | FAIL: one home write, then -EIO |
| JP-range-low | a tag naming block 0 of a 1 KiB volume: refused | FAIL: block 0 written |
| JP-self | tags naming journal block 9, the journal superblock, `jind:0`, and `jind:LAST` on the 4 KiB 262144-block volume: each refused | FAIL: written into the journal, all four (at `94f0e9e2` the `jind:LAST` case was refused at mount for its runs) |
| JP-revoke-many | 20,201 distinct revocations in one transaction, and 40,000 in three (two parts): replayed as e2fsck | FAIL: refused with -EIO (the 4096 table) |
| JP-revoke-count | revocation counts 15, 4100 and 18: refused by name with -117 | FAIL: -EIO |
| JP-revoke-parts | more than 32,768 revocation records, so the replay runs in two parts by a hash of the home block. Home block X is tagged in transaction 1 and revoked in transaction 3, with X's hash in one part and the tag's log position and the revocation block's in others: X not replayed, every other block as e2fsck -fy | FAIL: refused with -EIO (the 4096 table) |
| JP-recover-time | W1's log shape (about 23,300 tags) on the 4 KiB 262144-block volume (265 runs): the recovery mount's time with this change against the legacy replay's on the same image, both booted in one paired take (amended after r604v1): the head's median within 10% of the base's | no red of its own (at the base both arms are the legacy replay); judged only at the head, on a timed block |
| JP-layout-logged | a logged superblock grown by 4096 blocks, an added incompat bit, a moved bitmap, inode 8's map moved: each refused by name before any write | FAIL: applied |
| JP-big-journal-log | the 262144-block journal at 1 KiB (`-J size=256`, about 1028 map blocks), sparse with `lazy_journal_init`, with a committed log: replayed as e2fsck (the 4 KiB journal's committed log is trunk's JP-runs-lookup) | PASS (at `94f0e9e2`: FAIL, refused at mount, more than 64 runs) |
| JP-copies | a log of 3,000 small transactions, each logging the same descriptor block: replayed as e2fsck | PASS (today's walk keeps no copies) |
| JP-layout-wide | a volume past 2 TiB at 4 KiB (sparse, few inodes; more than 128 descriptor blocks) whose log copies its last descriptor block: replayed | PASS (today's walk watches nothing) |
| JP-EIO | a log read, a home write and the FLUSH after the homes each failed once: -EIO, the log kept, the next boot replays as e2fsck | PASS |
| JP-no-flush | a disk with no FLUSH: refused before any write | PASS |
| JP-cut-replay | the replay cut at each of its durable points: the next replay, by PAX and by e2fsck, gives every block | PASS |
| JP-errno | the descriptor without LAST_TAG through mount(2) and as `/`: 117 and the instruction panic line; a journal superblock refusal (s_start out of the log): 22; a log read error: 5 | FAIL: the first mounts (its transaction dropped), so no 117 and no instruction line; the 22 and the 5 hold |
| JP-root | the descriptor without LAST_TAG on the root, no initramfs: the refusal, `not mounted, -117`, the instruction line, the root panic, the disk unchanged | FAIL: the transaction dropped and the system boots |
| JP-rescue | the same disk from the rescue entry: fsck.ext2 reports it, exit 4, the disk unchanged; then the normal entry still refuses | FAIL: the normal entry boots |
| WX-rp-flags-deleted | the extent path's DELETED tag: replayed as e2fsck -fy (its witness changes from a refusal) | FAIL: refused |
| WX-rp-flags-revoke-overflow | the extent path's 4097 distinct revocations, one of them naming a tagged block: replayed as e2fsck -fy, that block not written (its witness changes from a refusal; amended after r604b) | FAIL: refused (the 4096 table) |

That is seventeen rows red and ten held (sixteen before the amendment after r604b), three of the held being J4's groups, and one timed measurement row,
JP-recover-time, outside the split. At `94f0e9e2` it was seventeen and nine:
- JP-runs left the list, since it is trunk's and green;
- JP-big-journal-log moved to held;
- JP-revoke-parts was added, red;
- JP-recover-time was added outside the split.

JP-copies, JP-layout-wide and JP-big-journal-log hold today only because today's walk keeps no tables of its own.
They keep the preflight from bringing its tables back, the 128 map blocks among them. Every red row is red for the
reason given, not for a build or a boot failure.

These stay as they are:
- J3, J4, J9, J10, J11 and the JF rows;
- every WX and WXR row but WX-rp-flags-deleted and WX-rp-flags-revoke-overflow;
- trunk's seven JP rows from #609 (JP-runs, JP-big-journal, JP-runs-lookup, JP-runs-ceiling, JP-runs-cost,
  JP-runs-cost-1g, JP-layout).

The preflight walks the log only when the journal has transactions. So JP-runs-cost's frames and JP-runs-cost-1g's
band, both measured on clean mounts, must not move.

## Plants, one hunk each on the change

- **Upper bound:** the target pass gets no upper bound. JP-late-bad-tag fails.
- **Wrap:** raw sequence numbers in the revocation test. JP-wrap-revoke fails.
- **Indirect:** inode 8's indirect blocks are not added to the list of blocks no tag may name. JP-self fails (its
  `jind:0` case).
- **No LAST_TAG:** a descriptor without one ends at its block's end. JP-flags-no-last fails.
- **Empty first:** the empty log is written before the first home write. JP-cut-replay and JP-EIO fail, the same
  ordering seen from two sides.
- **Slow:** the apply waits 1 ms after each home write, about 23 s over JP-recover-time's 23,300 tags, far past 10%.
  JP-recover-time fails, and it alone.
  - The other rows' logs hold a few blocks, so they gain milliseconds.
  - JP-copies' 3,000 transactions gain about 3 s, inside its boot's time.
  - JP-revoke-many's and JP-revoke-parts' logs are revocations, with few tags.

*Restated 2026-12-01, after the change was written and before any plant is cut.* The list above predates the one
replay. A plant in the preflight both paths share now reds the extent path's row with the ext3 one, and C7's log
(a descriptor without LAST_TAG) is also JP-errno's 117 case and JP-root's and JP-rescue's disk.

**Each untimed plant's record runs the same rows:** the JR rows (`--only jr`), the WXR rows (`--only wxr`), trunk's
JP rows (`--only jp`), tests/mpx6-root and tests/mpx6-fsck's rescue phase, all native BIOS. Its red set is exact
within them:

| Plant | Its one hunk | Red, exactly |
|---|---|---|
| Upper bound | `rp_target` drops `b >= vblocks` (the scan's and the apply's check both) | JP-late-bad-tag, WX-rp-late-bad-tag |
| Wrap | `rp_rv_has` compares raw sequences, not ordinals | JP-wrap-revoke, WX-rp-wrap-revoke |
| Indirect | kernel/ext2's journal walk stops adding inode 8's indirect blocks to #609's footprint, which `holds` reads | JP-self (its `jind:0` and `jind:LAST` cases), JP-runs-ceiling |
| No LAST_TAG | `rp_tags` takes a descriptor whose tags end at its block's end | JP-flags-no-last, WX-rp-flags-no-last, JP-errno, JP-root, JP-rescue |
| Empty first | `rp_apply` writes the empty log and FLUSHes it before the first home write | JP-cut-replay, JP-EIO, WX-cut-replay, WX-rp-EIO |

**Why each set is what it is:**
- **Upper bound:** the second tag past the volume passes the scan, the first is written home, and the write past
  the end fails. No other row tags past the volume.
- **Wrap:** only the wrap-revoke rows revoke across the 32-bit wrap. Without a wrap, raw and ordinal comparisons
  agree.
- **Indirect:** the footprint is also what JP-runs-ceiling counts (runs plus footprint extents). With the indirect
  blocks gone the count moves, so its exact-ceiling volume no longer sits where the row puts it.
  - PAX's own 4096-block journal (JP-runs-cost) keeps within the record's inline extents, so it holds.
  - The other logs tag home blocks only.
  - The alternative shape, a helper added for the plant, was ruled out: a plant must break the code the gate
    guards.
- **No LAST_TAG:** the descriptor's zero bytes then read as tags filling the block, the commit is not where the
  scan looks, and the transaction is dropped with the log emptied: the base's answer, on both paths and wherever C7's
  log is.
- **Empty first:** a durable point with the log empty and no home written. Every cut row and every EIO row of
  either path reads it.

**Each refusal for its own reason (amended after the plants' first record, before their second).**
- **What that record showed:** under the No LAST_TAG plant, JP-flags-no-last and WX-rp-flags-no-last held. Their log
  had two tags, the second SAME_UUID, which leaves the zero tail where a zero tag's UUID would run past the block.
  The UUID bound refused that log before the walk could reach the block's end, at the head and under the plant
  alike. So neither row had ever been red for the LAST_TAG check. JP-errno's 117 case shared that log. JP-root's
  and JP-rescue's one-block C7 did reach the end, and went red.
- **Every refusal case in jr.py now names its reason** by the words kernel/ext2's refusal line carries (scan_refused's
  names for the preflight's reasons, the logged-copy layout check, the legacy start check). A refusal for any other
  reason is red, by that reason's name. wxr.py does the same through the test kernel's `why` fact
  (notes/w1-replay.md).
- **Red first:** the commit that adds the check expects NOLAST of the two-block logs. JP-flags-no-last and JP-errno must
  be red there at the head, refused for CROSS. The next commit gives JP-flags-no-last a one-block case (NOLAST),
  keeps the two-block one asserting CROSS, and makes JP-errno's 117 log one block.
- **How each JR row is guarded.**
  - **By a plant above, with its reason asserted too:**
    - JP-late-bad-tag;
    - JP-wrap-revoke;
    - JP-self's `jind` cases;
    - JP-runs-ceiling;
    - JP-flags-no-last;
    - JP-errno's 117 case;
    - JP-root and JP-rescue;
    - JP-cut-replay and JP-EIO.
  - **By the asserted reason alone:**
    - JP-flags-unknown (FLAG);
    - JP-flags-uuid-cross (CROSS);
    - JP-range-low (RANGE);
    - JP-self's log and journal-superblock cases (SELF);
    - JP-revoke-count (REVBLOCK);
    - JP-layout-logged (the logged-copy layout check);
    - JP-errno's 22 case (the start check) and 5 case (IO).

**Slow** is the timed plant. It is recorded on a block kept for timed work, with JP-recover-time judged in a paired
take, the base against the plant (PAX_JR_TIME=1; amended after r604v1), and red there alone.
- The journal has no clock: `clock.wait_us` would need a `use`, a second hunk. So its one hunk re-reads the tag's
  log block 32 more times after each home write, with no write and no FLUSH moved.
- That is about 0.5 to 1 ms a tag, so 12 to 23 s over 23,300 tags, against about 1 s.
- In the untimed rows it reds nothing.

**JP-recover-time's judge is checked on made-up times before any take.** Its selftest feeds it pairs of times:
- one inside 10%, and one at exactly 10%: held;
- one past 10%: red;
- a head time missing, or a mount that did not answer 0: red by name;
- (amended after the first take) nine boots whose median is more than 5% over their minimum: not usable, so red when
  judged, and never a baseline.
- (amended after r604v1) the paired judge's cases, which replace the above: listed in that amendment.

A judge that cannot say red fails its selftest.

Each plant's rows are checked against a model of the walks before any run.
