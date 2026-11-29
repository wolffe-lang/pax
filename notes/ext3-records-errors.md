# A journalled volume records errors after named damage (written before the change)

Base: trunk `cd3dcf55`. pax#578: kernel/ext2 leaves an ext2 volume not cleanly unmounted when it named damage while
the volume was mounted read-write, but a journalled (ext3) volume is left clean: its read-write mount marks it in
use with needs_recovery and leaves s_state alone, and its unmount never clears the valid bit.

## What was measured first
Copies of a pinned-mke2fs ext3 image with s_state edited, held to pinned e2fsprogs 1.47.0 and Linux 7.2.4:
- `e2fsck -n` forces a check of a volume not cleanly unmounted (`was not cleanly unmounted, check forced`) and of one
  recording errors (`contains a file system with errors, check forced`); `-p` repairs either and marks it clean
  when nothing is damaged, and stops for a manual run when something is (`UNEXPECTED INCONSISTENCY`), setting the
  error bit itself.
- Linux mounts both, warning only on a read-write mount and naming the cause: `mounting unchecked fs` for a cleared
  valid bit, `mounting fs with errors` for the error bit. Its clean unmount leaves either state as it found it.

## What changes
- At a journalled volume's read-write unmount, and at its remount to read-only, when damage was named while it was
  mounted, s_state gets the error bit and keeps the valid bit (`clean with errors`), as e2fsck and Linux's ext4
  subsystem record the same event. ext2 is unchanged (left not clean, as today).
- A later mount by PAX, read-write and clean, leaves the error bit as it found it: only a checker clears it.
- PAX's mount report says `records errors` for a volume whose error bit is set, never `not cleanly unmounted` for
  that state.
- A volume with no damage named is written exactly as today.

## Rows, red first (the flag rows, every extent-row pass)
- The read-write flag copies end by unmounting (ext3 and ext2's extent-flagged copies) or by remounting read-only
  then unmounting (the inline-flagged copies), then are mounted read-write again, read and unmounted with no new
  error. The ext3 copies' state afterwards is exactly the error bit and the valid bit: red at trunk (clean).
- A new copy, the ext3 base recording errors, mounted read-write by an fstab line: the report line says `records
  errors` (red at trunk: `not cleanly unmounted`), its file reads, it unmounts, and its state afterwards still
  records errors.
- Every other row green at trunk and at the head.

## The plant
The helper never marks the error bit (one hunk): exactly the two ext3 state rows red.

## Prediction and what would falsify it
- Red at the red point: exactly the two ext3 state rows and the report row, in each of the eight passes. Green at
  the head everywhere; the storage suites (journal, root, partition, nodes, cache) green with their lines unchanged.
- Falsified by: any volume with no damage named written differently; an ext2 state or report line changing; a row
  red at the red point for another reason; the plant reddening any other row.
