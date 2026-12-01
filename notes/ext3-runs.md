# ext3 journals in any number of pieces (#609)

## What happened before

Mounting a journalled volume walks inode 8's block map and keeps the journal's contiguous pieces in a 64-entry
table. When the table is full, the mount is refused with "a journal in more pieces than kernel/journal keeps (64)".
This happens at every mount, clean or not, read-only or not.

mke2fs maps an ext3 journal with indirect blocks and places each one inline, just before the blocks it maps. So a
journal is in one run per indirect block, plus one per block group it crosses. Measured with the pinned mke2fs:

| Volume | Journal blocks | Runs | Indirect blocks |
|---|---|---|---|
| 8 GiB, 4 KiB | 16384 | 17 | 17 |
| 32 GiB, 4 KiB | 65536 | 67 | 65 |
| 128 GiB, 4 KiB | 262144 | 265 | 257 |
| 1 GiB, 1 KiB, `-J size=256` | 262144 | 1057 | 1029 |

Every ext3 volume mke2fs makes with its defaults at 32 GiB or more did not mount. A root installed by PAX was not
affected: its 4096-block journal is written first, as one run. The same table held an ext4 volume's journal (an
extent volume, mounted read-only): one in more than 64 pieces was refused by name.

## The change

**Runs.** A run is still 24 bytes (logical start, physical start, length), kept in logical order.
- The first 85 are kept in the run frame the table had, in bytes 0 to 2039.
- More runs go into frames of 170, named by an index frame of 512, taken from kernel/frames as the walk fills them.
- These index-held frames are freed when the volume's next mount begins.
- A journal of 85 runs or fewer, PAX's own included, uses the same frame as before, and no other.

**Lookup.** A journal block's volume block is found by a binary search of the runs.

**Footprint.** The same walk also records every block inode 8 holds, its log blocks and its indirect blocks, as
sorted physical extents.
- A run is recorded as it closes, and an indirect block as the walk reaches it, so mke2fs's inline layout arrives in
  order and makes one extent per group crossed.
- A journal whose blocks arrive out of order is sorted and merged once, after the walk.
- "Is this block the journal's" is a binary search of the footprint. Before, it checked only the log blocks.
- The first 4 extents live in the volume's journal record. Longer footprints get their own index.

**Ceiling.** A journal whose runs and extents together exceed 87,040 is refused by name, with the count:

    ext2: refused: vdb: a journal in N pieces, more than kernel/journal keeps (87040): recreate it (tune2fs -O ^has_journal, then tune2fs -j)

The largest journal mke2fs makes (10,240,000 blocks at 1 KiB) is in about 42,500 pieces. Only a journal fragmented
by hand reaches the ceiling.

**The walk** is still one pass over the journal's blocks, and it reads no block the mount did not read before. It
no longer asks `bmap` for each block. It reads each indirect block once, when it reaches it, and then the pointers in
it in turn. An extent-mapped journal (an ext4 volume, which is mounted read-only) is still walked through `bmap`, one
block at a time.

**The rest is unchanged.** The journal's size has no bound of its own.

## Mount time

The map is read again at every mount, so a mount's cost grows with the journal's size. Asking `bmap` for each block
cost about half a microsecond a block. A 1 GiB journal (262,144 blocks), mke2fs's default from 128 GiB up, then took
about 147 ms more than PAX's own volume at every mount (PAX's own: 1.9 ms). The 256 MiB default at 32 GiB took about
33 ms more. Almost all of that was the walk itself, and little was the disk: the 1 KiB volume reads four times as many
indirect blocks for the same journal blocks and was only 40 ms slower.

The walk by the map leaves the reading of the indirect blocks, 258 for a 1 GiB journal, and a few comparisons a
block. Its 1 GiB journal was predicted at 1.0 to 36.6 ms over PAX's (tests/mpx6-journal.d/jp.py gives the model),
and measured on a quiet host:
- **1 GiB journal:** 4.7 ms (BIOS) and 4.6 ms (UEFI) over PAX's own volume.
- **Model fit:** the 1 KiB volume against the 4 KiB one puts a read of the map at about 9 µs, and the walk at about
  0.01 µs a block.
- **PAX's own volume:** its mount fell from 1.7 ms on trunk to 0.4 ms, since trunk's walk asked `bmap` for each of
  its 4096 blocks too.
- **The 256 MiB default:** a mount takes 1.5 ms.
- **With `bmap` for each block again (the walk plant below):** the same 1 GiB journal is 139.6 ms over PAX's.

The band is judged only when both boots run under KVM: under TCG every instruction is emulated, and the time says
nothing of the walk.

## The frame is shared

Bytes 2048 to 4095 of the run frame belong to the extent journal's replay preflight, when it is present. The run
frame's bytes and the journal record's words have one owner each. tests/mpx6-journal.d/layout.py checks this from the
source's own constants, as the JP-layout row.

## Rows

The rows are in tests/mpx6-journal (`--only jp`, jp.py), each through mount(2) of a second disk from the probe's
`mounts vol`:
- **JP-runs:** a clean mke2fs-default 32 GiB volume.
- **JP-big-journal:** 262144-block journals at 4 KiB and at 1 KiB.
- **JP-runs-lookup:** committed logs across the storage's boundaries (runs 84/85 and 254/255) and at the ring's end,
  replayed as e2fsck -fy replays them.
- **JP-runs-ceiling:** fragment.py moves a journal into exactly 87,040 pieces, which mounts. At 87,041 it is
  refused by its count, and the volume is unchanged.
- **JP-runs-cost:** PAX's own volume holds the frames it held before (10). Its mount time is held to trunk's 25
  TSC-timed mounts.
- **JP-runs-cost-1g:** a 1 GiB journal's mount time over PAX's, within the prediction above.
- **JP-layout:** the static check above.

Before the change, all of these but JP-runs-cost were red on trunk, for the 64-run refusal alone. JP-layout was red
because the storage was not there.

**One existing row moves.** tests/mpx6-ext2's extent rows held trunk's refusal of an ext4 volume whose journal is
in 65 pieces (xr-fixture.py's J-journal_runs): EINVAL on a read-only ask and on a read-write ask, each with a line
naming the journal. That refusal was the 64-run table's, not the volume's. ext4 maps a journal through its extent
tree, with any number of extents, and the copy is otherwise the clean volume. With the change it mounts read-only,
its file reads as made, a read-write ask is mounted read-only as on every extent volume, and no refusal line names
it (XR-journal-runs, its -read, -umount, -rw-ask, -rw-umount, -e2fsck and -unrefused rows, in place of
XR-state-journal_runs-ro, -rw and -named). The disk is unchanged after the boot, as before.

## Plants, one hunk each on the change

A model of the lookup (the run storage and the binary search, on the pinned mke2fs's own maps) predicts each plant's
red rows:
- **Frame boundary:** the search reads one run early past the first frame. This reddens JP-runs-lookup's ring-end
  case.
- **First frame only:** the index is never consulted. This reddens JP-big-journal, JP-runs-lookup, JP-runs-cost-1g
  and JP-runs-ceiling's mounting case.
- **No ceiling:** the count is not held. This reddens JP-runs-ceiling's refused case.
- **Walk by `bmap`:** the walk asks `bmap` for each block again. This reddens JP-runs-cost-1g alone.
