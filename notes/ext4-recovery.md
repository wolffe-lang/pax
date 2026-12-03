# An ext4 mount recovers its journal (written before the first change)

Base: trunk `8dbe3423`. An ext4 mount reads the extent profile read-only (notes/ext4-read-only.md). The one replay
that checks the whole log before its first write (notes/ext3-replay.md) serves an ext3 mount and the extent test
entry (notes/w1-replay.md), but not an ext4 mount: `ext4_admit` answers a volume whose journal needs recovery with
`needs_recovery is set; this code reads only a clean extent volume and recovers none: check it offline (e2fsck -f)
and mount it again`, -EINVAL, and `open_journal` answers a journal whose s_start is set the same way. So a crashed
extent volume never comes back at mount. This change lets the ext4 mount recover it with the replay the test entry
already runs, then mount it read-only as today. It is the step before the writer (notes/w1-reservation.md: the
replay, then the writer, then the orphan list).

## What happens today

- An ext4 ask (mount(2), an fstab line, `rootfstype=ext4`) of an extent volume with needs_recovery set is refused by
  `ext4_admit` before the journal is mapped: -EINVAL, the offline line above, nothing written.
- One whose journal superblock has s_start set, needs_recovery clear, is refused by `open_journal`: `the journal holds
  transactions (s_start)`, the same offline line, -EINVAL.
- The test entry's kind (`K_WXREC`, `wx_recover`) recovers such a volume: the journal map's checks, the whole-log
  check, the FLUSH barrier, the apply, needs_recovery cleared; then the read path mounts it again from fresh reads.
  Only the test kernel reaches it.

## The change

- **An ext4 ask whose volume needs recovery runs that recovery first, then mounts as today.** "Needs recovery" is
  needs_recovery set, or the journal's s_start set: Linux's jbd2 recovers whenever s_start is set. The ext4 mount
  finds it where it refused it before (in `open_journal`, after the journal's map and superblock checks), says
  nothing, and lets the volume go; `mount_as` then runs the test entry's mount kind on it (inode 8's map held to
  262,144 blocks, no two of its ranges on one block, its extent tree blocks named; the log checked whole before any
  write; the barrier; the apply; needs_recovery cleared and flushed), lets that go, and mounts it again by the read
  path, so everything the mount reads is read after the replay. If that mount still finds the journal needing
  recovery, it is refused (-EIO) rather than replayed twice.
- **A read-only ask recovers too, as Linux does.** A read-only mount may write the journal's recovery: the homes the
  log names, the emptied journal superblock, and the volume superblock with needs_recovery cleared. Nothing else is
  ever written by an ext4 mount.
- **A disk that cannot be written is refused by name before any write:** `the journal needs recovery and the disk is
  read-only (VIRTIO_BLK_F_RO), -EROFS`, the ext3 mount's words, with nothing written and the log kept. kernel/block
  reports the device's write protection (`F_RO`: VIRTIO_BLK_F_RO, NVMe's NSATTR, USB's write protect; its disk line
  says `read-only`), and refuses any write to such a device in any case. The check is one added to the extent
  replay itself, after the log's check and before the barrier, when the log holds transactions or needs_recovery is
  set; the test entry goes through it too.
- **A damaged log is refused by name with EUCLEAN,** nothing written, the log kept, as on ext3; its reasons are the
  one replay's.
- **Still refused, unchanged:** an orphan list, recorded errors, an unclean state, and every feature bit outside the
  profile. They are checked before the recovery, so such a volume is refused with its log kept, and again on the
  mount after a recovery. Orphans are the writer's stage. Their offline line keeps its instruction and drops three
  words that would no longer hold: `…; this code reads only a clean extent volume: check it offline (e2fsck -f) and
  mount it again` (trunk's says `… a clean extent volume and recovers none: check it offline …`). The rows ask for
  `offline` and the reason, not those words.
- **An extent volume whose journal keeps a block map** (one converted to extents) is refused by name when it needs
  recovery, as the test entry refuses it, in words that no longer name the test entry: `the extent replay serves an
  extent-mapped journal only`. Clean, it mounts as today.
- **Nothing about a clean volume moves:** with no recovery needed, the ext4 mount takes the path it takes today.

kernel/ext2, and one line of the test kernel: kernel/journal (the replay's scan, checks and apply) and kernel/block
are unchanged. The test kernel's replay mode (kernel/kmain_journal_wx.lu, `rp_mode`) mounts the volume after its
adapter's recovery only when that recovery held: with this change an ext4 mount after a refused or failed recovery
would run its own, and WX-rp-EIO's witness (the log kept after a fault) would no longer be the test entry's alone.

## Rows and the prediction

**New rows, `tests/mpx6-journal --only xj`** (tests/mpx6-journal.d/jr.py with `--fstype ext4`; tests/mpx6-journal
gains the jx and jx1 disks, whose /etc/pax-run runs `mounts replay /dev/vdb /mnt ext4`, and `... once`). Each case is
an extent volume in PAX's profile (the pinned `mke2fs -t ext4` with wxr.py's feature list), its log written by
tools/mkjournal, a copy recovered by the pinned `e2fsck -fy` as the reference. They are the JR rows' cases and
witnesses, through the real ext4 mount; a replay row also asks that the mount after the replay answers from fresh
reads and that needs_recovery is cleared:

| Row | Witness | At the base |
|---|---|---|
| XJ-valid, -torn, -empty | J4's thirteen logs: e2fsck -fy's blocks, e2fsck -fn clean, the log empty; the next sequence as e2fsck's where the log held a transaction, the journal superblock as it was where it was empty | FAIL: each mount -1 EINVAL, refused for needs_recovery |
| XJ-wrap, -wrap-revoke | the 32-bit wrap, as e2fsck -fy | FAIL: the same refusal |
| XJ-deleted | a DELETED tag replayed as e2fsck -fy | FAIL: the same |
| XJ-flags-unknown, -flags-uuid-cross, -flags-no-last (one tag: NOLAST; two: CROSS), XJ-late-bad-tag, XJ-range-low (1 KiB), XJ-self (a log block, the journal superblock, the 262,144-block journal's extent tree block; the 4 MiB journal is one extent), XJ-revoke-count, XJ-layout-logged | refused for its own reason with EUCLEAN at every mount, nothing written, needs_recovery kept | FAIL: refused, but -EINVAL and for needs_recovery, not its own reason |
| XJ-revoke-many, -revoke-parts, -big-journal-log (1 KiB, 262,144 blocks), -copies, -layout-wide | as e2fsck -fy | FAIL: refused for needs_recovery |
| XJ-EIO | a log read, a home write and the FLUSH after the homes, each failed once: EIO, the log kept; a fault-free boot then replays as e2fsck -fy | FAIL: refused before any read, so no fault is reached |
| XJ-no-flush | a case disk without FLUSH: -1 EIO, refused for the barrier by name, the image as it was (JP-no-flush asks only for a refusal) | FAIL: -EINVAL, refused for needs_recovery |
| XJ-cut-replay | the replay cut at each durable point; the next replay, by PAX and by e2fsck -fy, gives every block | FAIL: no replay to cut |
| XJ-errno | no LAST_TAG: 117; s_start past the log: 22; a log read error: 5 | FAIL: 22 for all three |
| XJ-recover-time | about 23,300 tags: replayed, its time printed (one boot, not judged) | FAIL: refused |
| XJ-rodev | a committed log on a case disk attached read-only (QEMU `readonly=on`): kernel/block's line for vdb says `read-only`; every mount -1 EROFS, refused by name before any write, the image as it was | FAIL: -EINVAL and for needs_recovery (the `read-only` line is there at the base too) |
| XJ-orphan | a committed log and an orphan list (s_last_orphan 12): -1 EINVAL at every mount, refused for the orphan list, nothing written, the log kept | FAIL: refused for needs_recovery, not the orphan list |

That is 26 rows red at the base, none held. Their base answers are all one refusal, so each row is red for that
reason and none for a build or a boot.

**Rows that move, tests/mpx6-ext2's XR rows** (its J set: journal and state refusals). Two cases there are a
recovery, not a refusal, once this change is in. Each one's three rows today (`XR-state-<case>-ro` and `-rw`, each
mount -1 EINVAL; `XR-state-<case>-named`, two offline refusals) and its `XR-unchanged-state-<n>-J-<case>` row are
retired, and six rows take their place: the mounts `XR-state-<case>-recovered-ro` (0), `-recovered-read` (/a as
made), `-recovered-umount`, `-recovered-rw-ask` (0, mounted read-only), `-recovered-rw-umount`, and
`XR-state-<case>-recovered`: no refusal line, and the image after the boot byte for byte the one tests/mpx6-ext2.d/
xr-fixture.py predicts, on which it saves pinned e2fsck -fn's verdict (0):
- **J-needs_recovery** (needs_recovery set, the log empty, s_start 0): the clean control's bytes (needs_recovery
  cleared, nothing else written), and no `recovering the journal` line (the replay prints one only when s_start is
  set).
- **J-s_start** (s_start 1 on a log that holds no transaction, needs_recovery clear): the clean control with the
  journal's next sequence one past its own (s_start 0, nothing written home: what jbd2's recovery leaves), and a
  `recovering the journal: 0 transactions` line.
- At the base all twelve are red: each mount -1 EINVAL, refused offline, the image unchanged. Every other XR row,
  the orphan, error and unclean states among them, is unchanged and held.

**A new root boot, `rootlog`,** in the same harness: RL, the XR fixture's ext4 root image (R) with a committed log
written by tools/mkjournal, its one transaction /small's block with `read from the journal.\n` (R's /small's
length) at its start; booted with `root=/dev/vda rootfstype=ext4`. Rows: `XR-rootlog-line` (`root: /dev/vda (vda) on
/: ext4, read-only`), `XR-rootlog-recovered` (one `ext2: vda: recovering the journal: 1 transaction ...` line, before
the root line), `XR-rootlog-unrefused` (no refusal line for vda), `XR-rootlog-small` (/small as the log wrote it),
`XR-rootlog-six` (/six as made) and `XR-rootlog-end`. RL's image changes, so it has no unchanged row. At the base the
root is refused for needs_recovery and `/` stays the initramfs: the first five FAIL, `XR-rootlog-end` holds.

**Held, unchanged:** every other mpx6-ext2 row (clean ext4 mounts, the XR and E rows, XR-linux-required), the WX and
WXR rows (the test entry, its replay mode mounting after a held recovery only; `WX-closed` still finds no file outside
kernel/ext2, kernel/journal and kernel/block naming the test entry's calls), the JR and JP rows (ext3), J0 to J11
(J0's counts say nine archives and disks: jx and jx1 join them). The wording `the test entry's replay serves an
extent-mapped journal only` becomes `the extent replay serves …`; wxr.py's WX-rp-indirect asks for the words both
share, `replay serves an extent-mapped journal only`.

## Plants, one hunk each on the change

| Plant | Its one hunk | Red, exactly |
|---|---|---|
| No recovery | `open_journal`'s hunk back to trunk's: a journal with s_start set refused offline; needs_recovery on an empty log mounted with nothing cleared | every XJ row but XJ-orphan (25: its orphan check comes before the journal); XR-state-needs_recovery-recovered; XR-state-s_start-recovered and its five mount rows; XR-rootlog-line, -recovered, -unrefused, -small, -six |
| Read-only disk | the extent replay's write-protect check dropped | XJ-rodev (the block layer then refuses the first write: EIO mid-recovery, not EROFS by name) |
| s_start alone | only needs_recovery counts as needing recovery, not s_start | XR-state-s_start-recovered (the volume mounts, its log not emptied) |

## What it does not do

- Write anything else to an ext4 volume: the ext4 mount stays read-only, a read-write remount stays EROFS.
- Process an orphan list, or recover a volume that records errors or was not cleanly unmounted.
- Change the replay, its checks, its tables or its cost (notes/ext3-replay.md measured them), ext3, ext2 or the test
  entry's rows.
