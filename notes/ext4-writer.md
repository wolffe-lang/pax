# The extent writer behind the test entry (X2a), written before the first change

Base: trunk `6987dd3f`. The kernel reads ext4 extent trees, replays an extent volume's journal at mount, and admits
whole metadata operations into that journal (notes/w1-reservation.md). It writes no extent tree: kernel/ext2's
`bmap` answers no block to any allocation on an inode with EXTENTS_FL.

X2a is that writer, reached only through the test entry, as W1's admission was. The extent profile's mount stays
read-only to every other caller, and a read-write remount stays -EROFS. The read-write ext4 mount is the next change,
X2b.

## What the writer does

- **Allocation.**
  - A block written past an extent file's last mapped block extends the last extent when the physical block after it
    is free and the extent stays at or under 32,768 blocks. Otherwise it adds an entry.
  - A full root (four entries in the inode) moves into a new leaf block and the root becomes an index: depth plus one.
  - A full leaf (340 entries at 4 KiB) splits. A full index splits the same way, up to depth 5.
- **Truncation** trims and frees what lies past the new size:
  - an extent cut inside, or dropped whole;
  - a leaf left empty, freed and dropped from its index;
  - a tree with no extent left, back to depth 0.
- **`i_blocks`** stays exact: data blocks and tree blocks, in 512-byte units.
- **A write inside an uninitialized extent** (one a fallocate made, as Linux's, debugfs's and e2fsck's tools make
  them) splits it. The written blocks become an initialized extent, and the rest stay uninitialized and read as zeros.
- **Each step is one admitted operation** (kernel/journal's token). Its plan counts the worst case it can meet, which
  stays under the 128-block bound at depth 5:
  - the tree blocks on its path, and one new block a level;
  - the group descriptor and the block bitmap of each group it allocates in or frees from;
  - the superblock;
  - the inode's table block.

  A change to a block outside the plan aborts the journal, as WX-unplanned holds today.
- **Limits.** 4 KiB extent volumes only (the test entry's limit). No 64bit, flex_bg, metadata_csum or huge_file. Old
  indirect files on an extent volume are not written here.

**The test entry's calls,** named once in the test kernel's adapter:
- `ext2.wx_write(v, ino, fb, n, fill, now)`: n whole blocks from file block fb, each filled with byte `fill`, the size
  raised to their end.
- `ext2.wx_truncate(v, ino, size, now)`.

`now` was added to both calls when the change was written, before it was committed. It is the commit time an admission
uses when it commits the running transaction between operations (kernel/journal's `x_admit(v, now)`). The adapter
passes the test kernel's fixed time, as its other admissions do. It changes no row.

## Rows, red first

**`tests/mpx6-journal --only ww` runs `tests/mpx6-journal.d/ww.py`.** It boots kernel/kmain_journal_wx.lu on one disk,
wxE:
- the pinned mke2fs's 4 KiB extent profile (wx.py's feature list, 256-byte inodes, no flex_bg);
- 512 MiB, a 32 MiB journal;
- eleven empty extent files and one uninitialized range, made by the pinned debugfs in a fixed order, so their inode
  numbers are 12 to 22.

The guest mounts wxE as ext4 (read-only), opens it for admitted operations, runs the writes and truncations below
through the adapter, and reads each file back through the read path. It prints one facts line a file
(`WX ww-<file> ino=… r=… size=… blocks=… flags=… readback=… of=…`), closes the journal and lets the volume go.
ww.py then reads the image with the pinned debugfs (`stat`, `ex`, `cat`) and e2fsck -fn. The guest's file data is
written with whole-block writes only.

| file (inode) | what the guest does | what the row holds |
|---|---|---|
| extend (12) | blocks 0 to 99, ten writes of ten | one extent, 0 to 99, contiguous |
| ra, rb (13, 14) | six blocks each, interleaved one by one | each file six one-block extents at depth 1: the root moved into a leaf |
| la, lb (15, 16) | 1,400 blocks each, interleaved | each 1,400 one-block extents at depth 2, no leaf past 340 entries |
| ta (17) | 0 to 9, 20 to 29, truncated to 25 | blocks 0 to 9 and 20 to 24 mapped, the size 25 blocks |
| tb (18) | the same, truncated to 5 | blocks 0 to 4 mapped |
| tc (19) | 0 to 29 contiguous, truncated to 0 | nothing mapped, size 0 |
| td, tp (20, 21) | six blocks each, interleaved (depth 1), td truncated to 0 | td nothing mapped and size 0; tp's six extents as they were |
| unw (22) | debugfs fallocates blocks 0 to 15 (uninitialized); the guest writes 5 and 6 | extents 0 to 4 uninitialized, 5 to 6 initialized, 7 to 15 uninitialized; 0 to 4 read as zeros |

**The rows** (written byte by byte: each block's bytes by debugfs `cat`, and the guest's readback):

| row | holds | at the rows head |
|---|---|---|
| WW-fixture | wxE made as above, e2fsck -fn clean, the inode numbers 12 to 22, unw one uninitialized extent of 16 blocks by debugfs `ex` | PASS |
| WW-boot | the guest ran every step and halted, no PANIC | PASS |
| WW-extend | extend: every write 0, size 100 blocks, one extent, the bytes | **FAIL** |
| WW-split-root | ra and rb: every write 0, depth 1, six extents, the bytes | **FAIL** |
| WW-split-leaf | la and lb: every write 0, depth 2, 1,400 extents, every leaf at most 340, the bytes | **FAIL** |
| WW-walk | la and lb: for each written block the writer looks at no more than 24 tree entries (2 · log2 of a leaf's 340, and 8), counted by the kernel | added later |
| WW-hurt-told, WW-hurt-kept | la's tree with one entry damaged in the cache, the cache told of it or not: a write that uses the entry is refused (-EUCLEAN), and told of it, so is one that does not; made once the entry is whole | added later |
| WW-hurt-cut | a cut over a damaged entry of a leaf that was checked before: refused, nothing cut | added later |
| WW-trunc | ta, tb, tc, td: every write and truncation 0, the sizes and mapped blocks above; tp as written | **FAIL** |
| WW-unwritten | unw: the write 0, the three extents and their flags, the bytes, zeros where uninitialized | **FAIL** |
| WW-iblocks | every written file: the guest's i_blocks, debugfs's Blockcount and debugfs `ex`'s data and tree blocks agree, and the data blocks are the row's | **FAIL** |
| WW-fsck | e2fsck -fn clean on wxE after the guest | PASS |

**The rows head carries the adapter's base form.** The base has no extent writer:
- The write asks the read path's writer (`wspan`) for each block. The base's answer for an extent inode is no block:
  -EIO, `full` false. That is `r=-5`, nothing written.
- The truncation is answered `na`. The base's `truncate` reads i_block as block pointers, so on an extent inode it
  would free blocks the extent header's words name. The adapter does not call it there.

So every row that writes is red for the base's own answer, never for a build or link failure. WW-fixture, WW-boot and
WW-fsck hold at both heads: at the base nothing is written and the image stays clean. Nothing else changes at the
rows head: WX, WXR, JR, XJ and the ext2 rows run as they do.

The change replaces the adapter's two bodies with the two calls above. No row, expectation or fixture changes.

## Plants, one a behaviour, each one hunk in kernel/ext2 on the change's head

| behaviour | plant | red, exactly |
|---|---|---|
| extend | a write past the last extent never extends it; it always adds an entry | WW-extend |
| split | a leaf split that does not raise its parent's entry count | WW-split-leaf, WW-iblocks, WW-fsck |
| truncate | an emptied leaf's block left set in its group's bitmap | WW-fsck |
| i_blocks | a new tree block not counted in i_blocks | WW-iblocks, WW-fsck |
| uninitialized | a write inside an uninitialized extent marks the whole extent initialized | WW-unwritten, WW-fsck |

**The uninitialized plant's red set, amended before the change was committed and before any plant take.** It said
WW-unwritten alone. The plant makes unw's blocks 7 to 15 initialized while unw's size stays 7 blocks. e2fsck holds a
regular file's initialized blocks inside its size: only uninitialized blocks may lie past it, as fallocate's
keep-size ranges do. So WW-fsck goes red too. WW-iblocks holds: the data blocks are still 16.

The admission is W1's and is planted there: the WX rows and WX-unplanned. Here every split row would go red if a
split touched a block outside its plan, because the journal would abort.
