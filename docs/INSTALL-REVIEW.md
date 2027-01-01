# The install review list

`pax-install --review --target DISK --seed TEXT --user NAME --games yes|no [--ext4-preview]`
prints what an install would do and does none of it. It writes nothing, to any
disk. A second face shows this list on its review page.

## Form

One JSON object on each line, UTF-8. Every object has `"v":1` and a `record`.
Within version 1 a field never changes its meaning and never goes away; a
reader ignores fields and record kinds it does not know. Byte counts and
offsets are decimal strings, and each one that a person would see has a `size`
beside it, in the units the installer uses elsewhere ("500.1 GB", "1.0 TB",
or "less than 0.1 GB").

Names read from a disk (model, serial, volume label) are untrusted. Every
string in the list is printable ASCII: any other byte of a name appears as the
four characters `\xHH` (two hexadecimal digits), so a decoded name is safe to
show and nothing from a disk reaches a terminal as a control sequence.

The records, in this order:

1. `review`: `id`, `profile`, `games`, and `confirm`: `list` if the install
   allow-list names the disk, `person` if only a person can confirm it.
2. For each disk, the target first: one `disk`, then one `volume` for each
   partition.
3. `write`, one for each step that writes, in the order the apply runs them.
4. `end`: `writes`, the number of `write` records. A list without it is cut
   short and must not be shown.

```
{"v":1,"record":"review","id":"5f0c...e1","profile":"ext3","games":false,"confirm":"list"}
{"v":1,"record":"disk","disk":"vda","model":"","serial":"SCREEN-DATA","bytes":"268435456","size":"0.3 GB","table":"gpt","table_id":"0f3c...","fate":"erased","because":"the disk chosen"}
{"v":1,"record":"volume","disk":"vda","slot":1,"start":"1048576","bytes":"16777216","size":"less than 0.1 GB","system":"ext2","name":"Archive","fate":"lost"}
{"v":1,"record":"disk","disk":"sda","model":"QEMU HARDDISK","serial":"paxboot","bytes":"70254592","size":"less than 0.1 GB","table":"gpt","table_id":"8d73...","fate":"kept","because":"the boot stick"}
{"v":1,"record":"write","entry":1,"phase":"stick-log","disk":"sda","what":"the install log, on the boot stick","ranges":[["2097152","67108864"]],"size":"less than 0.1 GB"}
{"v":1,"record":"write","entry":2,"phase":"log","disk":"vda","what":"the install record","ranges":[["65536","65536"]],"size":"less than 0.1 GB"}
{"v":1,"record":"write","entry":3,"phase":"gpt","disk":"vda","what":"a new partition table","ranges":[["0","17408"],["268418560","16896"]],"size":"less than 0.1 GB"}
{"v":1,"record":"end","writes":3}
```

- `disk`: `disk` is the name today, `model` and `serial` as the system gives
  them, `table` is `gpt`, `mbr`, `none` or `unreadable`, `fate` is `erased` or
  `kept`, and `because` says why in words. A table that is `none` or
  `unreadable` does not show that the disk is empty.
- `volume`: `start` is the first byte of the partition on its disk, `bytes` its
  length; the extended partition of an `mbr` table holds others. `system` is what was recognized (`ext2`, `ext3`, `ext4`, `FAT32`,
  or `not recognized`), `name` is its label or empty, `fate` is `lost` or
  `kept`. A system that is not recognized is not shown to be unused.
- `write`: `entry` counts from 1; `phase` is the name the apply's progress
  events use; `ranges` are `[offset, length]` pairs on `disk`. The apply also
  keeps a log on the boot stick, so the first `write` of a list made with one
  stick attached has `phase` `stick-log`, the stick as its `disk` and the
  stick's first partition as its range. It is not a step with progress events. Where the
  formatter chooses the blocks, the range is the whole partition. Steps that
  only read back have no record.

## The disks to choose from

`pax-install --choices [--allow-list FILE]` prints the disks before one is
chosen, in the same form. It writes nothing, to any disk. The first record is
`choices`, with no other field. Then comes each disk with its volumes, with
the fields of the review but for `fate`: a `disk` has `can` instead, `true` if
it can be named as `--target`, and `because` says why or why not. The last is
`end` with `disks`, the number of `disk` records; a list without it is cut
short and must not be shown.

```
{"v":1,"record":"choices"}
{"v":1,"record":"disk","disk":"vda","model":"","serial":"SCREEN-DATA","bytes":"268435456","size":"0.3 GB","table":"gpt","table_id":"0f3c...","can":true,"because":"on the install allow-list"}
{"v":1,"record":"volume","disk":"vda","slot":1,"start":"1048576","bytes":"16777216","size":"less than 0.1 GB","system":"ext2","name":"Archive"}
{"v":1,"record":"end","disks":1}
```

## A review that is refused

When the disk cannot be used, or no plan can be made from the choices, the
list is one record, `{"v":1,"record":"refused","code":...,"reason":...}`, with
`code` `disk` or `plan`. The same refusal is written to standard error as one
`pax-install:` line that says what to do next.

## What counts as the same disk

`id` is the SHA-256 of the target's facts: model, serial, size, logical sector
size, table kind, table identifier, and each partition's slot, first and last
sector, type and unique identifier. The kernel's name for the disk and its
attach order are not facts of the disk.

`pax-install --install ... --reviewed ID` takes the id in place of the typed
line. Before the first write to a disk other than the boot stick's log it reads
the disks again and goes on only if the disk named by `--target` has exactly
the reviewed facts. Otherwise it writes nothing but that log and says which of
these holds:

- the reviewed disk is now under another name (the name is given);
- the disk under that name has changed since the review;
- two disks have the same facts and cannot be told apart.

## A disk that no list names

The stick is shipped with an install allow-list that names no disk
(docs/INSTALL-METAL.md). A program that shows the review to a person, and asks
them once more by the disk's name, may then pass their yes on:

`pax-install --install ... --reviewed ID --person-agreed ID`

Both must be the same id, so that the word holds for one review and no other.
With it the install goes on although the list names no disk. Nothing else is
let through:

- A list that names any disk binds the person too: a disk that is not on it is
  refused. So is every disk if the list cannot be read, has a line that is not
  well formed, or stands on none or more than one boot stick.
- The disk PAX runs from, a mounted disk, a read-only disk and a PAX boot stick
  are refused as always.
- The disk must still be the reviewed one, and no other may look the same.

It is a statement, not a lock: a program that has the rights to install could
make it without asking anybody. A script should not. It names its disk on the
list, and is refused without that.

A disk that reports no serial number can never be on the list. A person can
confirm it, since the review shows its model, its size and what is on it. Two
such disks with the same facts are refused, as they cannot be told apart. If it
is exchanged for another one of the same model and size with the same table,
or for a blank one while it was blank itself, that cannot be seen.

## The progress of an install

`pax-install --install ... --progress FILE` writes what the install does to
FILE while it runs. FILE must not be there: it is made new, readable by every
user, so the program that shows the progress need not be root. If it cannot be
made, nothing is written to any disk and the install ends with 1. What the
install does, and what it says elsewhere, is the same with and without the
file. If the file cannot be written later, the install goes on without it.

One JSON object on each line, in the form of the list above:

```
{"v":1,"sequence":1,"phase":"gpt","state":"started","step":1,"steps":22,"last_durable":null,"code":"ok"}
{"v":1,"sequence":2,"phase":"gpt","state":"durable","step":1,"steps":22,"last_durable":"gpt","code":"ok"}
```

- `sequence` counts the lines from 1. `phase` is the name that the list's
  `write` records use; the steps that only read back have names of their own.
  `step` counts up to `steps`, which is known before the first write.
- `state` is `started`; `durable`, once the step is on the disk; `complete`,
  once, after the last check; or `failed`, and then nothing follows.
- `last_durable` is the last step known to be on the disk, or `null`.
- `code` is `ok` or the kind of failure, and a `failed` line has a `reason` in
  words. An install that is refused before its first step has one line, with
  `phase` `prepare`, `step` 0 and `code` `moved`, `changed` or `twin` for a
  review that does not hold (see above), `disk` or `plan` for the refusals of a
  review, `unconfirmed` or `source`.

A file whose last line is not `complete` or `failed` belongs to an install that
runs, or that was cut. The last line may be half written.

## From an install stick's own account

The desktop of an install stick is meant to run as an ordinary account, and the
disks are root's. `pax-setup` stands between the two: one rule of `sudo`'s, which
only the stick has, lets that account run this program and nothing else. No image
has it yet.

```
pax-setup --choices
pax-setup --review  --target DISK --user NAME --games yes|no
pax-setup --install --target DISK --user NAME --games yes|no --reviewed ID --person-agreed ID --report REPORT
```

Every word stands at its place, and there is no other: none names a file, a
program or a file system. `REPORT` is `install-DIGITS-DIGITS`. The program then
becomes `/bin/pax-install`, which checks everything again that it checks for root.

- It runs only on a stick that was started to install: `/` is in memory, the
  kernel was not started with `pax.upgrade`, nothing is mounted at `/mnt/target`,
  and `/usr/share/pax-install/stick/user` is there and root's alone.
- An install has to lead a session of its own without a terminal, so that it
  goes on when the window or the login session ends. What the installer says is
  in `/run/pax-setup/REPORT.out`, its progress in `/run/pax-setup/REPORT.progress`.
  Everybody may read both.
- One install at a time. After one that was killed, the next waits until every
  program that it had started has ended too.
- It ends with 2 for wrong words, and with 1, in one line, for every other refusal.
