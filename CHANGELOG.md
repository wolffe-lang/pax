# Changelog

pax has no release yet; this file starts with px17, whose contract asks
for a paragraph under an Unreleased heading. Earlier work is told in
`notes/` (one note per lane) and the planning repository's
`sprints/pax/index.md`.

## Unreleased

- **Writing and copying large files on ext4 takes less work.** PAX gave a file each block of 4 KiB in a step of its journal of its
  own. It now gives it all the blocks that lie free in a row in one step, up to 128, when a program writes that much in one
  call, and a copy writes 128 KiB at once. Calls that write one block are as before.

- **Copying files is faster, and other programs wait less for it.** A copy (`cp`, and every program that uses `sendfile` or
  `copy_file_range`) read its source in single blocks of 4 KiB and held up all other programs while it waited for each. It now
  asks for up to 128 KiB at once and lets the others run meanwhile. A virtio disk now takes that much in one request too, as
  AHCI and NVMe disks did. On a slow disk with other writes waiting, the rest of a copy no longer holds the others up.

- **`sync` no longer passes over a volume when another one is unmounted meanwhile.** It could answer without having written the
  next volume, whose last changes a power cut then lost.

- **Writing back a large mapped file no longer holds up every other program.** `fsync`, `msync`, `sync` and the kernel's own
  flusher wrote the pages of a file changed through a mapping while they held the kernel's lock, for as long as the disk took.
  They now wait for the disk without it and go on from the page they had reached.

- **Copying a large file on ext4 no longer stops short or fails on a healthy disk.** A copy made inside the kernel
  (`copy_file_range`, `sendfile`, so `cat file > copy` too) filled the disk cache faster than the disk took it. The copy now
  waits for the disk at its start, keeps its place, and does not hold up the other processors meanwhile.

- **Writing to an ext4 volume whose free space is scattered no longer takes minutes.** For each new piece of a file PAX looked
  through the whole volume for 128 free blocks in a row, and on a volume with none it did so again for every piece, while all
  other programs waited. It now remembers which parts of the volume have no such run, until something there is deleted. The
  blocks a file gets are the same as before.

- **Ctrl+Alt+F1 and on switch between text terminals.** So does Alt+F1 and on. Each keeps its own screen and typing; half a
  typed password never appears on another. A terminal has to be opened by a program first: none has a login yet.

- **Numbered text terminals.** A session on `/dev/tty2` can change its modes, write and ask its cursor position
  without moving the cursor or changing the picture on `/dev/tty1`. The extra grids are allocated on demand.

- **Kernel messages leave a session’s screen alone.** A warning or a program exit no longer overwrites a prompt,
  editor or terminal multiplexer. The serial port and the kernel log keep the messages. A panic takes a clean screen.

- **A boot entry for package maintenance.** The boot menu of an installed ext3 or ext4 system has a second entry, `PAX package
  maintenance`, which opens the maintenance prompt. The system still starts by itself after the same five seconds. A new install
  has the entry, an image upgrade adds it to an older system, and `pax-boot` keeps it when the kernel changes.

- **An ext2 volume stops at the first write its disk refuses.** PAX went on writing around a refused block for 10 seconds, and
  could leave a name that led to nothing: opening it answered an I/O error after every restart. Now the block is tried once
  more at once; if the disk refuses it again, nothing of the volume's structure is written any more and the volume is read-only
  until it is unmounted. Every name then leads to its file or is gone, as after a power cut. The same happens when the disk
  refuses new data of a file: its size and place are not written after that. ext2 can still write them before the data, and
  then the file shows what stood in those blocks, as after a power cut. ext3 and ext4 volumes stop through their journal, as
  before.

- **An ext4 volume that Linux left with unfinished work mounts.** Linux keeps a list of files that were deleted while a
  program had them open, or were being shortened, when the power went. PAX refused such a volume. It now finishes the work
  at the mount, a read-only one too, as Linux does, and says how many files it was. A damaged list is still refused by name.

- **A power cut while a file in many pieces is shortened on ext4 no longer leaves zeros in it.** A file in more than 64
  pieces, or spread over more than 48 block groups, is shortened in several steps, and the journal can be written between
  two of them, on a busy machine or when the pieces are far apart. The file then kept its old size with blocks of zeros.
  Each step now stores the size it has reached, so what is left is a shorter file. A deletion cut by the power can
  still leave the file's space in use until `e2fsck -f` runs, whatever its size.

- **Directories that Linux made on ext4 can grow, and removing one leaves nothing behind.** A new name in such a directory
  answered "No space left on device" once its block was full, and `rmdir` left the volume with errors for `e2fsck`.

- **A long symbolic link survives a power cut whole on ext4.** Its inode, target and name were not always written together.

- **A rename can refuse to replace.** `renameat2` takes RENAME_NOREPLACE, in memory and on ext2, ext3 and ext4 volumes: when the
  new name is there the answer is EEXIST and nothing has changed, whoever made it and however late. Until now PAX refused the
  flag, so a program that publishes a finished file under its final name could not do it without the risk of destroying one that
  had appeared there meanwhile. RENAME_EXCHANGE and RENAME_WHITEOUT are refused by name as before. A taken name in `/dev`, `/proc` or `/sys` answers EEXIST
  too. README.md says what a rename keeps across a power cut on each file system. tests/mpx6-noreplace runs one
  program on PAX and on Linux: every case, and four races whose outcome is exact whoever wins.

- **A rename between two file systems in memory is refused.** With `/` in memory, `rename(2)` from it into a tmpfs, out of one, or
  from one tmpfs to another moved the name. It now answers EXDEV, as Linux does, and `mv` copies instead.

- **`fsync` and `msync` say so when a page written through a shared mapping could not be put on the disk.** They answered 0 when
  the page had no block and none could be had: on a full disk, and on ext4 also while the disk cache was full of data on its
  way out. The journal now waits for the disk there instead of refusing, so those pages are written. Where there is no room
  the calls answer `ENOSPC`, or `EIO` for another fault, and the page is kept for the next try. Pages still without a place
  at the shutdown are counted on the volume's last line.

- **Deleting or emptying a file no longer stops all writing to an ext4 volume.** It could when the file is in more than four
  pieces and had just been changed, on a machine busy enough to fill a journal transaction, or when it is in very many
  pieces. The volume gave up with "aborted after an I/O or resource failure" and took no more writes until it was mounted
  again. No disk had failed: the block that holds the file's map had not been planned for.

- **A power cut can no longer leave the EFI partition one that PAX refuses to open.** A cut between the writes of a
  sector into the two FATs left them different, and `paxfat` then refused the whole volume, so no upgrade or boot
  maintenance could read or write it. It now reads the first FAT, as the firmware and the loader do, and makes the
  second the same before its next write; FATs that differ in any other way are still refused.

- **An upgrade no longer takes a path it cannot read for one that is not there.** Any failure to look at a path on the
  installed system was planned as "nothing there", so a read error could put the new image's file over one the user
  had changed, or write a `/etc/shadow` with every account locked over the passwords. Now only a missing path, or one
  below a file, is absent; any other failure refuses the upgrade before it writes, naming the path and the error.

- **An upgrade no longer takes a live file away with a leftover.** A power cut inside one rename on an ext2 root can
  leave a file with two names that counts one; removing the temporary name freed the file the other name still held. The
  upgrade now stops at that file and says to run `e2fsck -f`.

- **An upgrade puts back a lost boot file.** When the kernel, the loader or its configuration was missing on the EFI
  partition, `pax-install --upgrade` stopped after it had written the root, and running it again stopped at the same
  place. It now makes the missing file, and its directories, and reads each boot file back.

- **A key pressed too early no longer spoils a login.** Delete, pressed for the firmware's setup and still waiting when the
  login prompt came, became the start of the name, and `root` was refused. login, su, sudo and passwd now drop what was typed
  before a prompt. In a name, a key without a letter (Delete, an arrow, F1, Escape, Tab) adds nothing, so the line shows what
  is read. In a password every byte typed after the prompt still counts. Backspace takes a whole letter, é too; before, it left
  half of one and the answer was thrown away. `sudo -S` and other input that is no terminal are read as before (pax#1232).
  The live medium's login does the same with the shell it has: `root` after an early Delete is `root`.

- **A read waits for its inode and block map off the kernel lock, as it does for its data.** One that was missing from the cache was
  read in place with the lock held, behind whatever the disk was doing, a flush included, and every other processor that
  entered the kernel waited too. A waiting read also keeps the few buffers it needs next, so a busy writer cannot take them
  (pax#970, its first step, for `read` and `pread64`; opening files, page faults and starting programs are not changed yet).
  `write` and `pwrite64` wait for the inode and the block map of the file they write over in the same way.

- **Reading a file while another program writes is fast again, and no longer holds up the whole machine.** Beside a program that
  writes a long file on the same disk, a program that reads in small pieces got a MiB in 5 to 22 seconds instead of 0.04; now it
  gets it in 0.05 to 0.06. When the disk cache was full of data waiting to be written, a read asked for its blocks hundreds of
  times over: they took each other's place before they were used, and for up to a fifth of the time the kernel lock was held,
  where every other program waits. A read now takes each block as it comes, asks only for what the cache can hold, and lets
  waiting writes go first. So do a program's start and the first touch of a mapped file (pax#1208). A block that cannot be
  read is refused a few times over two reads, not some 500 times.

- **Clocks no longer gain 1.3 seconds a day.** CLOCK_MONOTONIC, CLOCK_REALTIME, file times and the kernel log's times counted
  each 10 ms tick as 10.000151 ms, the length of a timer that PAX no longer takes its tick from. They ran 15 parts in a million
  ahead of the kernel's own clock. A tick now has one length everywhere, and a check holds every module to it (pax#1193). Times
  already stored in files and the date read from the machine's clock at boot do not move; only what is counted from boot does.

- **A missing early screen mapping no longer stops boot.** Before clearing the screen, PAX checks the loader's
  mappings over every row, including padding. If the console cannot draw safely yet, it keeps the text and
  replays it once the kernel maps the framebuffer itself.

- **Early boot steps show on a board's two-digit display.** The console kernel writes a code for each step up to
  its first line and a fault code before trying to report an exception. The kernel log also gives the last memory
  region the loader reported. See [the codes](docs/BOOT.md#reading-the-boards-two-digits-when-the-screen-stays-black).

- **Boot images use Limine 12.11.2.** The loader now includes the highest memory region when an allocation grows
  the map, even when that region is the framebuffer. It also bounds VT-d shutdown waits and skips unusable graphics
  modes. Disk and installer tests use the same loader pin as the images.

- **A PATH that ends in é no longer stops a login.** With such a PATH in /etc/login.defs, login and `su -` stopped with
  `wolf-trap: bounds`. They now read the line by its bytes, as sudo does, and su and passwd name an option letter they do not
  know as it was typed.

- **The machine has a name.** The installer asks for one, with `pax` as the default, and writes it to /etc/hostname; at boot the
  kernel takes the name from there. The prompt shows it on the console, over ssh and under sudo, and `uname -a`, `uname -n` and
  `hostname` answer with it, where the prompt said `user@?` and `uname -a` failed. root can change it while the machine runs,
  with sethostname(2) or by writing /proc/sys/kernel/hostname. An upgrade leaves /etc/hostname as it is, and does not make one
  where there is none. A missing or unusable file gives `pax` and a line in the kernel's log that says why.

- **sudo works with names that are not ASCII.** `sudo cat café.txt` stopped with `wolf-trap: bounds` before the command ran,
  and a comment in /etc/sudoers whose last letter was é stopped sudo for everybody. sudo now cuts words, policy lines, prompts
  and host names between characters. Its log keeps every byte of a word, and a newline in a directory's name or in the words
  of `sudo -s` is written there as `#012`, so that one command cannot write a line that looks like another's.

- **One kernel can be linked many ways, to time it fairly.** Where the linker puts the code can make a kernel several percent
  faster or slower with nothing changed in it. `tools/build-kernel --link-seed N` links the kernel in an order drawn from N, and
  `--relink` does so in seconds from an earlier build's objects, so that two kernels can be compared over several links of each.
  The kernel as it is always built does not change. docs/BOOT.md says how to compare.

- **share finds an idle processor from two masks.** On the way out of the kernel with threads queued, `share` read
  every processor's record to find the lowest-numbered idle one with no RESCHED in flight. kernel/smp now keeps a mask
  of idle processors and one of RESCHEDs in flight, updated where each record's CURRENT and POKED change, and `share`
  reads the two words. It picks the same processor. SHARE-CENSUS finds every write of either word and wants its mask
  updated after it.

- **A return to ring 3 skips the signal walk while it can find nothing.** Every return ran kernel/signal's
  `on_return` checks (an exit stop owed, a tracer's signal or stop, a signal to take, a stop to park in, a suspend to
  resume), though almost every return finds none. Each slot now has a return word: each write that can give one of the
  checks work marks the thread's word or its process's, and an untraced thread whose two words are clear returns at
  once. A walk that finds nothing clears them, keeping the process's while a signal is pending for it or it is
  stopped. RET-CENSUS finds the writes itself, from what the checks read, and is red on any write that could give a
  check work with no mark after it. /proc/pax-held counts the two ways (`klock-held ret-ways`). RET-FAST wants 95 in
  100 of a one-processor probe's getppid returns fast. SIG-PROMPT, a new kind at 4 processors, wants signals raised on
  one processor taken at the target thread's next return, from a getppid loop or a ring-3 spinner.

- **The disk cache gives way when a program needs memory.** Pages of files that had been read stayed in memory, and a program was
  refused although they could have been had again from the disk. Now the clean pages of disk files that nobody holds go first; only
  when they are not enough is a program refused, or, for a request of root's, an ordinary program ended (pax#1111). What is given
  back is kept for the one who asked, and two who ask take turns. `MemAvailable` in /proc/meminfo counts what would be given back,
  and there is a `Shmem` line. Pages of files that are open or mapped do not give way yet.

- **A full file system in memory no longer says ENOSPC while a page of a disk file could be given back for it.** The search for such
  a page stopped after 2,048 steps, so with many files in memory a write could be refused and the same write granted a moment later.
  The search now goes by the disk's files alone and finds the page if there is one.

- **The image's `pxg` is paxage v0.6.0, and it can upgrade itself.** `user/pxg.pin` moves from `ed35fd52` (v0.3.0) to `e6101ba4`
  (v0.6.0, the same wolf 0.2.44, lupin 0.1.63 and std pins); the archive digest is `179a00a3…`. At the package maintenance prompt, which
  the word `pax.maintenance=pxg` on the kernel's command line opens, an installed ext3 or ext4 system can now set packages up with
  `init`, install and upgrade them from `https://pkg.lupp.us/pax/`, and replace the client itself with the package `pxg`: the next
  start tries the new client and puts the old one back when it fails.
  An ordinary start still changes no package. Until the image updater knows of a client on trial, start the system once before an
  image upgrade when `pxg status` names one. The tests read the client's version from the pin (pax#520).

- **`restart` and `poweroff` at the maintenance and the rescue prompt.** Until now the only way out of either was the power
  button. Both end the system as `reboot` does: programs ended, disks written, the root left clean. Package work that waits
  for recovery stays as it is, and the next start recovers it first. Rows `PXG-GATE-restart-*` and `PXG-GATE-poweroff-*`
  (`tests/mpx5-init.d/gate.py`).

- **Images and installed systems have a recovery copy of the package client**, `/usr/lib/pax-recovery/pxg`: the same bytes as
  `/bin/pxg`, in a file of its own. A system with packages starts it before anything else, to finish or undo work that was cut.
  An image upgrade adds it to an older system. Rows PAIR-image and PAIR-install (`tests/distribution-pxg`).

- **Root can always get in when memory has run out** (pax#1111). A password check takes 128 MiB, so when an ordinary program had
  taken all memory nobody could log in to stop it, not even root: the last 8 MiB are root's, and they are not enough. Now a
  request of root's that finds no memory ends the ordinary program that holds the most, waits until its memory is back, and is
  then answered. The program's terminal and the kernel's log say so. When a user started the program of root's that asks
  (`sudo`, `su`, `passwd`), that user's own programs go first. Nothing of root's is ended, and nobody is when it would not be
  enough or when root's own program is the large one (over 256 MiB, and larger than the one that would end). What a program that
  has already ended still held is given back first. An ordinary user's request is refused as before.

- **A command line cannot take root's last 8 MiB** (pax#1103). `sudo`, or any set-user-ID program of root's, starts when only
  that memory is left, and until now its whole command line came from there: up to 256 KiB for each start, and one start at a
  time on each processor, so on a machine with 32 processors a user could hold all of it. Now 16 KiB of a command line do, and
  the rest is asked for as the user who typed it: with memory full, a longer one is refused, ENOMEM. Nothing changes while there
  is memory, or when root makes the call. The number is `ROOT_ARG_FRAMES` in kernel/execctx.

- **Two parts of the kernel no longer share one word of each process's record.** The mark that a touch of memory found none left
  (kernel/vm) and the count that tells a reader without the kernel lock whether a descriptor's words are whole (kernel/files) were
  both word 6097. The first wrote over the second, so when memory had just run out a small read could take a descriptor that was
  still being changed for a whole one; and the line that says the last 8 MiB are root's was sometimes left out. The mark has word
  6098 now, and AREA-WORDS (tests/mpx6-smp) is red when a word has two names.

- **A read of `/dev/mouse0` takes no memory** (#1132). The first read of a record in a boot took a page and kept it until the
  machine stopped. If there was no page to take, the refusal was remembered as if it were one and the record went to physical
  page 0, which the kernel does not own: **on a machine started by BIOS, where that page is not mapped, the kernel panicked** (a page fault
  at 0xffff800000000000); with UEFI the page was overwritten, at that read and at every later one. The record's words now go from the
  queue to the program directly. Rows MOUSE-PAGE and MOUSE-FULL (tests/mpx6-usb), the second on a machine with every page taken.

- **A small read of a file already in memory no longer takes the kernel lock.** `pread64` of up to a page from a regular
  file on a disk volume is answered before the lock when its pages are in memory and its buffer is the program's own.
  Everything else goes the locked way as before, with the same answers. One thing a program can see: when a signal meets
  a change of the file or of the descriptor inside one call, bytes of the buffer past the count returned, up to the length
  asked, may have been written. kernel/README.md says exactly which. tests/mpx6-smp adds the `readfast` kind, on an ext2
  volume: READ-TAKEN, READ-SAME, READ-REFUSE, READ-RACE-UNMAP, READ-LATE-CLOSE, READ-LATE-OPEN, READ-RACE-DUE
  and READ-INODE-PUBLISH, and the `readoff`
  kind's races run on the kernel's own answer. CLOCK-FAST-STATIC now follows an answer into every module and knows the
  copy routines, and FS-CENSUS asks that whatever an answer reads before the lock is marked with the reason it may.
  READ-INODE-PUBLISH-STATIC holds the order in which a new inode becomes visible to such a read, and READ-SHARED-STATIC
  that a file's page index and the open permits are atomic wherever such a read and a writer may meet.

- **A file can be kept from a reader that holds no kernel lock.** Nothing reads a file that way yet; this is what has to
  be true before anything may. A change that such a reader could meet half made (a frame given back, the page index
  deepened, a file's bytes and size written, truncated or punched) now bars the inode first: new readers are refused
  and those already inside are waited for, so a read stays whole against a write. A descriptor's words are stored
  between two moves of a sequence word, and a thread's exec waits for the readers in its process before it moves the
  process area. tests/mpx6-smp adds TREE-BAR, which holds every write of kernel/tree to a declared class, and a
  `readoff` kind, whose test image reads a page before the lock and stops half way while another processor changes the
  file: READ-RACE-DUP, -GROW, -TRUNC, -CLOSE, -WRITE and -EXEC, READ-DRAIN, and READ-SHORT-PROMISE for what a short
  read leaves past its count.

- **The last 8 MiB of memory are root's, whatever they are asked for** (pax#1103). An ordinary program could take
  memory to the last page, and then no service of root's could start again. Now every kind stops there for a user:
  mmap, brk, mprotect and mremap (ENOMEM), fork (ENOMEM), a thread (EAGAIN), a program's start (ENOMEM), a pipe
  (ENFILE), bytes in a socket (ENOBUFS), the text of an open /proc file (ENOMEM) and a file (ENOSPC). Root goes on to
  the last page that no program was promised. It is a floor and no count: nothing is kept of who holds what.

  Memory mapped with MAP_NORESERVE, and a private copy of a file's page, are taken at the first touch, where there is
  no call to refuse: the touch ends in SIGSEGV, or SIGBUS for a file's, as it did with no memory at all. The kernel
  says once for each process that the last memory is root's. A program's stack was promised when it started, and a
  process that gives root up keeps what it was promised as root.

  A set-user-ID program of root's starts there for any user, so `sudo` can. For that call the kernel holds one page and
  one open file of its own until the call ends, and 16 KiB of the program's arguments are root's too. There are never
  more such calls at once than processors.

  tests/mpx4-ready runs a new program, floor: eighteen rows, one for each kind of memory and for root's side of each.

- **Open files are no longer counted for the whole system** (pax#1102). The kernel kept 2,048 for all processes
  together, and a running program holds one for its own file, so two processes of one user could leave nobody, root
  included, able to start anything. An open file is now 128 bytes of memory of its own. What bounds them is each
  process's 1024 descriptors (EMFILE) and memory (ENOMEM); open, socket, accept, eventfd2, epoll_create1 and execve no
  longer answer ENFILE. The last 8 MiB of memory are root's: open files and epoll objects of other users stop there.
  /proc/sys/fs/file-nr's third number now says that no count bounds them.

  execve, flock, unlink, a read-only remount and fstat of a network socket each looked through every open file in the
  system. They now ask what the file's own openers share. A rename still looks at that one file's openers. An
  unlinked file's name is kept once, not once for each opener. An eventfd is kept in its own open file, so there is no
  number of those either.

  tests/mpx4-ready runs a new program, openmany, on PAX and on Linux: 5,000 open files at once, each kind past 2,048,
  programs started beside them, 3,000 eventfds, writers, locks and names among many, no memory, root's 8 MiB, and what
  it all costs beside 20,000 open files.

- **A signal's delivery no longer gives the kernel lock back on another thread's stack** (pax#1109). When a processor
  switched to a thread with a signal to take, and another processor was changing that thread's memory, the delivery let go
  of the kernel lock while still on the stack of the thread it had just left. Another processor could run that thread, or
  free its stack, and the kernel then panicked in many shapes or hung: 9 of 23 boots of a signal-heavy workload on six
  processors. The delivery now waits with the lock held in that case. Any other place that gives the lock back checks its
  stack first and stops the kernel by name. The delivery alone asks whose stack it is on; system calls, which pass the same
  gate, do not pay for it. tests/mpx6-smp: STACK-GIVE-STATIC.

- **Epoll objects and eventfds are no longer counted for the whole system** (pax#1092). The kernel kept 16 epoll
  objects and 64 eventfds for all processes together, and every program written in wolf that waits takes one of each,
  so sixteen ordinary commands at once were enough for the next to fail with ENFILE. An epoll object is now memory of
  its own, taken when it is made: 4 KiB up to 63 registrations, 20 KiB at the most, 256. There are as many eventfds as
  open files. What bounds both is each process's 1024 descriptors (EMFILE), the 2048 open files in the system (ENFILE;
  pax#1102 is about those) and, for epoll, memory: epoll_create1 and epoll_ctl answer ENOMEM when there is none.

  Closing a file used to look through every registration of every epoll object. It now moves one count, however many
  objects there are. The new file /proc/pax-ready says how many epoll objects, registrations, eventfds and open files
  are in use.

  tests/mpx4-ready runs a new program, epollmany, on PAX and on Linux: 72 epoll objects held by 24 processes at once,
  as many as one process has descriptors, 200 registrations in one object, objects shared across fork, left open at an
  end, a kill and an execve, no memory left, and 100 eventfds at once, with all memory back after each.
  tests/mpx6-services' S10 held every epoll object of the machine while a service was started again; one program now
  holds 512, and the service is back at its first start.

- **alpha has units for burrowd and logd.** The images ship `burrowd.unit`, `burrowd-key.unit` and `logd.unit` in
  `/usr/lib/alpha/units`. They are used only when the boot chooses alpha; the default is still the boot's hooks. Under
  alpha burrowd starts once its host key is there, both services are started again however often they end,
  `alpha status` shows them, and a restart of burrowd leaves open ssh sessions alone. pax-upgrade and pax-boot stay
  hooks: both write the EFI partition and share no lock.

  `tests/mpx6-services` boots an installed system's shape and reaches it over ssh (S1-S12): the services up, killed,
  ending at once, restarted under an open session, left by a killed alpha, at a shutdown, with no host key, with no
  epoll object left, and with the hooks chosen. `tools/check-image-units` has the image's own alpha read the units when
  an image is built and refuses an error, a warning or a unit that could be given up; `tests/distribution-units` holds
  its refusals.

- **An inode number the tree has no record for ends in a named panic.** kernel/tree finds a record, and its side word, by
  arithmetic on the number, and a number past the last record led to words that are not the tree's: a blank answer, or a
  page fault that named nothing. Both ways now ask first, and the kernel stops with `PANIC tree: no inode 0x<number>`.
  No system call gives such a number; the check is for the next mistake. tests/mpx3-tree's T9 boots a small kernel,
  kmain_inode_range, that asks about the first number never used and one far past it.

- **init can start alpha, the service manager.** With `pax.services=alpha` on the kernel command line, or
  `/etc/pax-services` holding the word `alpha`, `/bin/init` starts `/bin/alpha manager --kmsg` after the package gate
  and the boot's records, and keeps it: an end is one line and another start, a second later and doubling to a minute.
  The command line's word wins over the file. Nothing changes without them: the boot's hooks run, which is the
  default. Under alpha a hook runs unless a unit has its name, and every hook runs when alpha is missing or refuses to
  start. `user/alpha.pin` moves to alpha 0.1.0, the alpha the images already take.

  `tests/mpx5-init` boots each case (I30-I41): alpha's parent, session and descriptors; a kill, and runs that exit 0
  and 2; no alpha, and one that cannot run or refuses; the wrong word, the wrong file and which of the two wins; hooks
  that a unit replaces; a stale state file; the shutdown; and the recovery console, where nothing starts. It finds
  alpha by the name in `/proc/PID/stat`, and a listing without pid 1's own name fails.

- **/proc says how large a process's address space is, and how much of its memory it shares.** VmSize and `stat`'s
  field 23 repeated the present pages, and RssFile and RssShmem were always 0. VmSize now includes what is reserved,
  promised or mapped from a file and not touched yet. RssFile counts present pages of files on a disk, RssShmem those
  of files in memory and of shared memory, and RssAnon the rest. All of it is worked out when the file is read, from
  the ranges the kernel already keeps, so mapping, touching and unmapping pages cost what they did. A read costs more
  the larger the ranges a process has touched: about 0.3 us for each 2 MiB of them on a 12th generation Core i7.
  tests/mpx5-forks' proc-size, proc-size-vfork, proc-shared-file, proc-shared-copy, proc-shared-edges and
  proc-shared-memory hold the numbers to mappings of known size.

- **/proc/meminfo says how much memory is file cache, and that there is no swap.** It had MemTotal, MemFree and
  MemAvailable only. Buffers is the block cache and Cached is every frame the file tree holds: files on a disk, files
  in memory and shared memory, with the few index frames that come with them. SwapTotal, SwapFree and SReclaimable are
  there and 0. Both counts were already kept, so reading and writing files costs nothing more. tests/mpx6-ext2-cache's
  IOCOUNT-MEMORY holds them to files of known size as they are read, written and removed.

- **An ended process counts one thread until its parent waits for it.** `/proc/<pid>/stat`'s `num_threads` and
  `/proc/<pid>/status`' `Threads` said 0 for one, which Linux never does, so a monitor that checks its records
  dropped the process and counted no zombie. A leader that ends before its other threads was left out of the count as
  well; it keeps the process's pid, and is counted. tests/mpx5-forks' proc-zombie-threads and proc-ended-leader
  hold both files to Linux's numbers.
- **The parts of one lock for every program that changes an installed system.** The system updater and the package tool
  each take a lock the other does not know, so both can change one disk at once. `user/targetlock` finds and takes one
  shared lock, and proves under it which disk the root is on, so that a program cannot lock one system and write
  another. docs/BOOT.md describes the files and the rules.

  `tests/mpx6-install --only target-lock` runs its cases on Linux, and `--only target-lock-guest` on real mounts in a
  guest: a second disk, a copied tree, a directory with a copy of the lock inside the volume, a damaged and an enlarged
  disk, and a mount table that the kernel cut short.

- **`pax-boot` takes that lock, and writes only its own root's disk.** One hold covers a whole command, and the tools it
  starts to write keep the lock if it is killed. `--root DIR` used to read the system at `DIR` and write the running
  system's boot partition; it now means that system's own disk, needs root, and a `--disk` that names another one is
  refused. Exit 7 means that something holds the lock; every other failure is 1. On a root with the lock, unfinished or
  damaged package state refuses every write. `status` says why updates are refused, and tells anybody but root that its
  answer was not checked. No installed system has the lock yet: that comes with the installer.
- **Every processor uses the boot processor's cache attributes.** The framebuffer is mapped write-combining through
  entry 5 of the page attribute table, a register each processor has its own copy of. Only the boot processor's was
  read. The boot protocol gives that table's layout but does not say it holds on every processor, and the power-on
  table has write-through there, so nothing showed that another processor drawing on the screen used the same memory
  type. Now each application processor compares its table with the boot processor's before it runs a program, sets it
  where it differs and reads it back; one that still differs is stopped by name. The boot says
  `cpus: cache attributes the same on N processors (S set), pat 0x...`, and names each processor that was set.
  Rows CPU-PAT (tests/mpx6-cpus) and SMP-PAT (tests/mpx6-smp, a processor given the power-on table first).

- **A display device, `/dev/display0`, and a way back from it.** One program at a time can hold the screen: it maps the
  framebuffer's pixels with the kernel's own cache attributes, and `/dev/keys0` and `/dev/mouse0` speak to it alone. The
  console keeps its text while it is not drawn. The kernel takes everything back when the holder releases it, closes
  it, exits, crashes, execs or is killed, and before the last lines of a panic, a processor's fault and the machine's
  end, whatever other processors are drawing. Ctrl+Alt+Backspace takes the display back and kills its holder. The mapping is left out
  of a forked child and of the resident count; a system call given an address in it answers -EFAULT, and a touch
  after the display has gone back is SIGBUS. Queries are positional reads, requests are one written record, and
  there is no ioctl. Suite tests/mpx6-display.

- **A key event device, `/dev/keys0`.** Every press and release on each PS/2 and USB keyboard as a 32-byte record: the
  key's USB HID usage, the modifiers after it, the keyboard's number and the time on CLOCK_MONOTONIC. The Super keys,
  Menu, Print Screen and Pause, which the console drops, are in it; a held key is one press. A positional read answers
  which keys are down, for a reader that fell behind. The records are for the program that holds the display, and at any other
  time there are none, so what is typed at the console is never queued. The console's own input is unchanged. Suite
  tests/mpx6-display.

- **A pointer record's time is CLOCK_MONOTONIC's** (#1087). Records from `/dev/mouse0` were stamped with 10,000,000 ns
  a tick, while clock_gettime counts 10,000,151, so the two drifted apart by about 1.3 s a day. Row mouse-time
  (tests/mpx6-usb) holds every record's time to a whole number of the clock's ticks, between two readings of it.

- **getcwd answers in /proc, /sys and /dev/pts, and three calls check what they were given** (pax#1075). A working
  directory under /proc or /sys, or /dev/pts itself, was taken for a directory of the file tree, so getcwd answered a
  wrong path or an error there, or the kernel panicked. It now answers the directory's own path: `/proc/self` as
  `/proc/<pid>`, as on Linux, and -ENOENT in the directory of a process that has been reaped. Three other calls took
  something for a file or a directory of the tree without asking. sendfile and splice onto a process's mem file are now
  -EINVAL, as on Linux; write and pwrite there are unchanged. `/dev/tty`'s descriptor on a pseudo-terminal, opened again
  as `/proc/self/fd/N` or `/dev/fd/N`, is now /dev/tty again, and open makes a file's descriptor only for an inode of the
  tree. rmdir of /dev/pts is now -EACCES to a user and -EBUSY to root.

  tests/mpx3-tree has a session for them, kinds-user: `tree kinds`, a new role of its probe, run as an ordinary user on
  PAX and on Linux and compared line for line, with an NVMe disk for the one directory a virtio disk does not have.

- **A test that forces a signal's delivery on another thread's stack** (pax#1109). tests/mpx6-smp has a kind `stackgive`,
  at 2, 4 and 16 processors. A thread with a signal to take is switched in on another thread's kernel stack while its own
  memory is held on another processor, in five shapes, 40 rounds each. The test kernel counts the times it gives the
  kernel lock back there. STACK-GIVE wants none, and at least 20 forced cases in each shape.

- **A parent is told of a child's end once it can collect it** (pax#1112). When a process with several threads ended while
  one of them was still on another processor, SIGCHLD came at once, but wait4 with WNOHANG answered that nothing had ended
  until that thread had left, and no second signal came. A program that asks once for each signal, as `timeout` does, then
  waited for good or until a limit of its own. The signal is now sent when the last thread has left its processor, as on
  Linux. The same holds for a tracer; one that is not the parent could sleep for good even in a wait4 without WNOHANG, and
  is now woken. A child whose parent ends in the meantime is told to the process that inherits it. A child with one thread
  is told as before. tests/mpx6-smp: WAITID-NOTICE, TRACE-NOTICE-PROC, TRACE-NOTICE-THREAD, TRACE-NOTICE-BLOCK, NOTICE-HEIR,
  NOTICE-PROMPT (a parent that runs from the end until it is told) and NOTICE-STATIC.

- **A test that asks for a child at the moment its parent is told of its end** (pax#1112). tests/mpx6-smp has a kind
  `exitnotice`, at 2 and 4 processors. A child with three threads ends itself while the test kernel holds one of them on
  another processor for 200 ms. WAIT-NOTICE wants wait4 with WNOHANG, called once when SIGCHLD arrives, to answer the child
  and its status, as Linux does, and exactly one signal. Children with one thread are the control. A
  round whose parent stopped waiting before the child had ended is not read, and too few rounds left is no reading. A
  child that is there to collect though no signal came is a failure.
- **A futex wake that finds nobody waiting no longer takes the kernel lock.** A private `FUTEX_WAKE` (or
  `FUTEX_WAKE_BITSET`) reads the count of the waiters on its address and answers 0 when there are none. In a parallel
  compile these are most of the calls that enter the kernel, and each used to queue for the one lock. A wake that finds a
  waiter, a wake without the private flag and every call with an error go the locked way as before. No wake is lost: a
  waiter is counted before it looks at its word for the last time, and the wake reads the count after a full memory
  barrier. tests/mpx6-smp: WAKE-FAST-TAKEN, -FORKED, -SLOT, -REFUSE, -NOLOST, WAKE-ORDER and WAKE-FENCE-STATIC.
- **The kernel counts the threads that wait on private futexes.** A table of 65,536 counts, by a hash of address space
  and address, is raised before a private `FUTEX_WAIT` looks at its word for the last time and lowered when the thread
  leaves the wait, by whatever way. It is what a wake reads to learn that nobody waits. It takes 512 KiB of memory.
  `/proc/pax-cpus` has a new line, `futex counts sum N waiting W`: the table's sum and the threads found waiting, equal
  unless the count is wrong.
  tests/mpx6-smp: FUTEX-COUNT reads both at 20 points where the number is known; FUTEX-COUNT-STATIC holds the order.
- **A private futex is its address space and address, not the page frame behind it** (the private half of #924).
  PAX matched every futex by its word's physical address. For a futex with `FUTEX_PRIVATE_FLAG` that went wrong when
  the frame changed or was used again: a waiter on a never-written page of a private file mapping (a program's
  initialised data can be one) was missed by the wake after the page's first store, which had moved the word to a new
  frame; and a waiter whose page was unmapped could be woken by whoever was given the frame next, in any process. Now a
  private wake reaches exactly the waiters of its own address space on the same address. So two things a program could
  see before are gone, as futex(2) says they should be: a private wake no longer reaches a waiter through a second
  mapping of the page, nor a waiter in another process. A futex without the flag is still its page's.
  tests/mpx6-smp: WAKE-ALIAS, WAKE-SPACES, WAKE-COW, WAKE-REUSE.
- **A futex wait reads its word whole.** The final compare of `FUTEX_WAIT` and `FUTEX_WAIT_BITSET` (and every other
  aligned 4-byte read of a process's memory) is one aligned 32-bit load, where it was four byte loads: a sibling's
  store on another processor could fall between them and the wait compare a value the word never held (stores of 1
  and 256 read as 0 or 257), then park with no wake owed or answer -ETIMEDOUT for -EAGAIN. tests/mpx6-smp holds the
  read to one load (MM-FUTEX-LOAD) and races 8,192 zero-timeout waits against such a sibling at 4 and 16 processors
  (MM-FUTEX-ATOMIC).

- **passwd, su and sudo turn the echo off before they show their password prompt.** Each wrote its prompt
  (`New password: `, `Password: `, `[sudo] password for <user>: `) and only then turned the terminal's echo off, so
  for a moment the prompt was on the screen while the terminal still echoed: a password typed at once, by a fast
  typist or a paste, could show on the screen as it was typed. login already turned the echo off first.
  user/auth/secret.lu's `secret_ask`, the read the three share, now does too.

  A new image in tests/mpx5-sudo, echotty (user/elf/echotty.c), starts each program on a pseudo-terminal whose
  output is held by VSTOP, so the program's first write, its prompt, waits, and reads the terminal's echo bit
  while it waits. Rows E1 (passwd), E2 (su) and E3 (sudo) want the echo off before any byte of the prompt
  arrives, three runs each. A program that writes first waits with the echo on every time, so no timing decides
  the row.

- **MEM-OWNCALL-ENDED judges a refusal only on a round that was armed** (pax#1055). The owncall kind's ended rounds
  set the end flag after the parent's 1200 ms look whether or not the look had seen the caller waiting by its key.
  When the look missed, the caller ran its call to the end and exited by itself (status 0x0), and the round was judged
  as a refusal that failed. Four of 22 hosted boots at sixteen processors failed that way on 2026-12-24. Now a round's
  group is ended only once its caller is seen waiting. A try whose look misses ends nothing: it prints
  `try T not seen: ...` and whether a restart wait was counted while it ran (the kernel's total, so a counted wait
  does not show that the caller waited). The round then starts again with a fresh child, at most four tries in all,
  then prints `not armed in 4 tries`. The judge reads a round never armed, or one ended without its caller seen
  waiting, as `not armed`, a forcing failure; the kernel was asked no refusal there. The armed round whose caller was
  ended in place and still returned (seen 1, status 0x500, refused 0, seen under KVM) fails as before, in the same
  words. OWNCALL-PROBE-LAYOUT now holds the probe to its armed end, its bound of four, and its control switch
  (`OC_FORCE_MISS`, which makes each ended caller call after the hold) left off. An armed round's end now follows its
  look at once: the round reads the wait once more into a buffer, ends the group if that read still shows the caller's
  key, and prints its dumps afterwards. Under KVM the dump printed between the look and the end took a median 233 ms
  of a 252 ms hold, and most failing rounds' callers had returned before their end was sent. A caller gone by that
  read is a missed try (`not waiting at the end`). The ended line says how long that read took (`read-us`), how long
  after its end the end was sent (`end-after-seen-us`), and when the ender ended the group, with whether the caller
  was back from its call by then (`ender-after-seen-us`, `caller-back`; `ender none` when the group exited by itself
  first). The times run from the read's end: under emulation the read itself takes 3 to 55 ms, no gap the kernel
  could act in. A caller still waiting by that read, not yet back when its group was ended within a tenth of the
  boot's hold (`pax.brkgap`, 10 ms at the shipped 100 ms), and returning anyway is the refusal's red with that time
  beside it; an armed round ended later is red and says the end came late. No kernel change.

- **The inode-fetch counts run 10,000 calls, not 100,000.** tests/mpx6-ext2-cache's FETCH-PREAD, FETCH-FSTAT and
  FETCH-STATX boots made 100,000 reads, fstat or statx calls each. A count is two boots' cache hits apart over the
  calls, and both boots make the same lookups of their own (under 80 a boot), so 10,000 calls hold each count to the
  lookup: even 100 lookups of drift move it 0.01, against bands 0.5 from the count. The fstat and statx boots took
  about 34 s each under TCG; at a tenth of the calls they should take about 8 s, about a minute less each leg. rows-selftest.py pins the 10,000
  and shows one lookup a call more or fewer still reading outside its band.

- **Reading a clock no longer takes the kernel lock.** `clock_gettime` (every clock PAX serves, 0 to 11), `time` and
  `gettimeofday` are answered before the kernel lock, the first calls the dispatch and its return permit answer,
  whenever every target the call names lies inside one page of the caller's own that is present and writable.
  The value is the one the locked path computes (kernel/user's `clock_ns`: the tick count and the boot's epoch, each
  read once), so the two answers cannot differ, and no reading goes back on any processor. A target that is NULL, not
  yet backed, copy-on-write, a file's page or shared memory, or that crosses a page boundary, and an unknown clock, go
  the locked way and are answered as before. The store lands in a frame that stays the caller's until the call
  returns: interrupts stay off from the system call to its return, nothing on the way answers a shootdown, and every
  free of a user frame waits for the shootdown's answers. Setting the wall clock is still refused. tests/mpx6-smp
  adds a `clock` kind (CLOCK-FAST-TAKEN, -FORKED, -AGREE, -BACKED, -COW, -FILE, -CROSS, -REFUSE, -MONO, -UNMAP)
  and CLOCK-FAST-STATIC; -FORKED calls from a forked and exec'd process's main thread, as every compiler process does.

- **A large directory's hints are sized once, at its first block.** A listing of a plain ext2 directory makes its
  hints as it reads each block. The table they go in grew by doubling, and each doubling moved every entry into a
  new, zeroed table: about two moves a name and twice the final table zeroed. That made a cold listing of 100,000
  names 6.4% slower and one of 250,000 names 7.8% slower than without hints. Now the table is taken at its final
  size when block 0 is seeded: block 0's names (not `.` and `..`) times the directory's blocks, at 3/4 load. The
  slot's words are read once a block. When that size is refused, the table grows from one page as before. A
  doubling no longer holds two tables at once, so the 250,000-name directory's table peaks at 1,025 pages instead
  of about 1,538. `/proc/pax-io`'s `ext2-dir` line ends with `moved`, the entries doublings moved. tests/mpx6-ext2's
  E17 wants none moved in a one-pass listing, the 250,000 directory's own peak at most 1,025 pages, and the
  3,000-name directory's table at 8 pages.

- **An application processor's record takes the pages its size needs.** kernel/smp mapped one page for each
  application processor's record, whatever kernel/percpu's SIZE was, with an unmapped guard above it up to the idle
  stack. A record past 4096 bytes would put its last words in the guard: the first application processor to touch one
  takes a page fault, while a boot on one processor passes, because the boot processor's record is boot/isr.S's
  pax_cpu0, SIZE bytes of its own. The record is now mapped in SIZE rounded up to whole pages, and a record that
  would leave no page of guard below the idle stack is refused. Shipped records are one page, so no boot changes but
  the bring-up line's size of a window, which is now computed. A new row, CPU-RECORD-FIT, runs in the processor
  census before any boot. It reads SIZE, pax_cpu0 and the record's mapping, and is red when SIZE passes the pages
  mapped, when no page of guard is left, or when pax_cpu0 is not SIZE bytes.

  The test build (tools/build-kernel --test-words) now has a record one page longer than the shipped one
  (tests/mpx6-smp.d/record-tail.patch), so each application processor's record spans two pages. Each processor
  stores its index in its record's last word, on the second page, first thing at its entry, and the boot processor's
  private-state check reads every one back. A new row, SMP-RECORD-TAIL, wants each read back in every test-built boot
  with two processors or more. RECORD-TAIL-PATCH and KERNEL-NO-TAIL keep the patch applying and out of the shipped
  kernel. The test build now copies boot/, as the lock's detail build does, to grow CPU 0's record with SIZE.

- **SMP-STOPWRITE's drains end at 200 ms** (pax#1015). The trace kind's stop rounds read the pipe until it was empty,
  two of each round's drains while the writer still ran. Under TCG a pipe call costs far more than the writer's 20 us
  pause, so the reader and the writer took the kernel lock in turn and every read found the byte just written: a drain
  could run for minutes and the boot miss its 240 s bound with no line. Each drain now ends when the pipe is empty or
  200 ms on, and the round's line counts the drains that ended at the bound. A new row, SMP-STOPWRITE-BOUND, runs the
  same drain against a writer that keeps the pipe full and wants it back within 1 s; a drain that reads until the pipe
  is empty does not come back within 1 s there. The kernel is unchanged.

- **A check that every page a process can see reads zero at its first read.** The shipped kernel is unchanged: each
  place that zeroes a page for a process (kernel/vm's anonymous pages and MADV_DONTNEED's pages, kernel/elf's exec and
  load pages, the stack pages of kernel/process and kernel/paging) and kernel/paging's new page tables now names its
  page to the test words, which do nothing as shipped. A test build given `pax.zerocheck` counts each zeroing by its
  place and first fills the page with 0x5a bytes, so a zeroing that falls short leaves bytes behind, and reads each
  new page table just after its zeroing. The SMP probe's zerocheck kind, at one and sixteen processors, reads its own
  bss, then a worker a processor reads every page it is handed before writing any: an exec'd image's bss, untouched
  stack pages, eager, MAP_NORESERVE, shared and PROT_NONE-made pages, an mremap's growth, brk's growth, pages mapped
  again after an unmap, pages after MADV_DONTNEED. Seven rows judge it (ZERO-BSS, ZERO-STACK, ZERO-MMAP, ZERO-BRK,
  ZERO-REUSE, ZERO-DONTNEED, ZERO-TABLES), each also wanting the fills behind its pages counted, so a place whose
  fill is never seen cannot pass.
- **KLOCK-HELD-LEDGER reads each held counter beside its ledger read.** The probe printed the lock ledger's text
  between the ledger read and the held counter's read. On a slow console that print held the lock long enough that,
  when the probe moved to another processor between the reads, the two windows fell on different processors and (b)
  went red with nothing wrong. The probe now makes both reads first and prints after, saying the TSC cycles each
  pair spanned (`SMP-LEDGER pair R cycles P`). (b) allows the holds closed inside the pair, and fails when a pair
  line is missing. The shipped kernel is unchanged.

- **A resident read no longer reads its inode.** A pread64 of a volume file's resident pages fetched its inode through
  the block cache for the file's size and for relatime's answer, twice a call after #1016. The file's tree node now
  keeps both, with the stamp of the two buffers the inode was read from, refreshed after each of the 17 places in
  kernel/tree that change a volume inode's size or times. A read uses them while both buffers still hold the inode
  and fetches as before otherwise, so an inode block given back and then failing still answers -EIO. Measured with
  #1016 against a build with neither, pread64's time under the kernel lock fell from 1.72 to 1.21 us a call at one
  job, and its share of the lock's hold at sixteen jobs from 37% to 30%. FETCH-PREAD now wants no lookup; the new
  PREAD-SIZE-COHERENT and PREAD-RELATIME (`churn readcoh`) guard the size and access time a read sees around each
  change, and the row self-test's SIZE-CENSUS holds the 17 places to their refresh.
- **A large directory's lookups no longer walk it from its first block.** A lookup on a plain ext2 volume read the
  directory's blocks from logical block 0 until it found the name, so listing a directory of N names in B blocks and
  asking each name's inode (`ls -l`, a tree walk, a status scan) read about N x B / 2 blocks: 250,000 names in 977
  blocks did not finish in ten minutes. kernel/ext2 now keeps hints for up to four large directories a volume (two
  blocks or more, no htree flag, no extents, no journal): where each name's record is, taken only from blocks a
  listing or a lookup already read, in order from block 0. A hint is never an answer: its block is read again and
  walked from its start to the record, which must hold the exact name, so a hint can only save a walk. A name
  without a hint, and every name that is not there, is looked for from block 0 as before; a hinted block that cannot
  be read answers EIO, never absence. A change to a directory, the inode's release, an unmount and a remount drop its
  hints, and every fault the volume counts drops all of its hints. The hints take at most 16 MiB of memory in all, and
  none while fewer than 64 MiB are free. `/proc/pax-io`'s last line, `ext2-dir`, counts lookups, the directory blocks
  they and listings read, hints, collisions and pages held. tests/mpx6-ext2's E17 judges the listing and every
  lookup of 8,193 names (at most N + 2B directory blocks), 3,000 names with colliding hint hashes, a warm hit, a miss,
  an unlink and a rename on a read-write volume, and a hinted block failing after its hint was made (EIO).

- **A stat of a volume's file fetches its inode once, not ten or twelve times.** `fstat`, `stat`, `lstat` and
  `newfstatat` read a volume inode's bytes through the block cache once for each field they answer from it: the
  owner twice, the size, the blocks, and each of three times twice (for its seconds and its nanoseconds); `statx`
  twice more for the birth time. They now take every such field from one read of the bytes: two cache lookups a call
  where there were twenty or twenty-four, each under the kernel lock. Every field answers as before. In the one case
  that differs, the inode's block given back and failing between two of the old fetches of one call, the old answer
  mixed real fields with zeros; every field now comes from the one read. An inode that cannot be read at all still
  answers zeros. tests/mpx6-ext2-cache counts the lookups of 100,000 fstat and statx calls (FETCH-FSTAT,
  FETCH-STATX, 1.5 to 2.5 a call) and compares both calls' fields with what debugfs reads from the disk afterwards
  (STAT-SAME).

- **A read of a volume's file fetches its inode twice, not eight times.** A `read` or `pread64` of a regular file on
  an ext2 or ext3 volume read the inode's bytes through the block cache for its size twice in kernel/files and twice
  again in kernel/tree, and four times more for relatime's test after the copy: sixteen cache lookups a call, each
  under the kernel lock. Now the size is read once and handed on, and the three times come from one fetch: four
  lookups. When an access time moves is as before, and so is every answer but one. If the inode's block cannot be
  read again after the call's size check (its buffer given back, then the disk failing it), the read used to answer
  EIO from kernel/tree's second size check. Now it answers the bytes it was asked for, from the size it checked in
  the same hold of the kernel lock, and the next call that needs the inode answers EIO. An inode whose block cannot
  be read at a call's first fetch still answers EIO (tests/mpx6-ext2's E16 rows). tests/mpx6-ext2-cache counts the
  lookups of 100,000 reads of a resident page from the books of two boots (FETCH-PREAD, 3.5 to 4.5 a read), and
  pins the one changed answer with a test build that fails the inode's block just after a read's size check
  (FETCH-EIO: that read answers its bytes, the next -1 EIO).

- **The futex call's outcomes are counted, and the kernel lock's detail is a build of its own.** `/proc/pax-held`
  adds a line of the futex call's outcomes: wakes that woke no one or some (and how many), waits whose word differed,
  whose deadline had passed, that slept, that timed out, refused calls, and the waiter links wakes walked.
  tests/mpx6-smp holds them to a known window exactly (KLOCK-HELD-FUTEX). `tools/build-kernel --klock-detail` builds
  a kernel with the lock's detail, off by default and absent from the shipped and test builds: `/proc/pax-calls` (each
  system call's takes of the lock and the held cycles of the timed ones, each class's log2 histogram of hold times
  and its longest), and in `/proc/pax-held` the timed holds' path-walk, user-copy and file-read cycles and the return
  path's steps. tests/mpx6-smp judges them in a `detail` kind and their absence in every other (KLOCK-DETAIL-OFF).

- **Each processor counts how long it holds the kernel lock, and why.** `/proc/pax-held` (new) says, summed over the
  processors and then for each, the fresh takes of the kernel lock by what the entry came for (file, memory, futex and
  process calls, any other call, a fault, the tick, any other interrupt, a retake after a call made off the lock), the
  TSC cycles held from the take to the release store for one take in 8 on each processor, and the cycles waited while
  holding it: for a disk, for a shootdown's answers, for an mm or shootdown word, and in kernel threads' runs.
  tests/mpx6-smp holds the sample to one take in 8 exactly (KLOCK-HELD-SAMPLE) and, with every take timed by the test
  build's `pax.heldevery=1`, the counter to the lock ledger's takes, holds and keys (KLOCK-HELD-LEDGER).

- **Each processor counts its waits for the kernel lock.** `/proc/pax-cpus` ends each processor's line with
  `klock-wait C klock-free F klock-waits K klock-timed T`: the entries that waited (K), the TSC cycles the timed ones
  among them (T, one in 8) waited in the lock's entry from their first look that did not take the lock to just before
  their claim, and the part of those cycles they found the lock free on another processor's turn. Scale C and F by
  K / T. Lines before the processors say the turns passed over since the boot and the pass-over bound (`klock
  passovers P pass-cycles B`) and the sample (`klock wait-every 8`). An entry that takes the lock at its first look
  reads no clock and writes nothing, an untimed wait one count, and no clock is read holding the lock. On a 16-job
  build at 16 virtual processors the unsampled counters cost 0.51 +/- 0.31 s of a 31 s build. tests/mpx6-smp holds the
  counters to a slow call of known length (KLOCK-WAIT-COUNT), to a waiter held 60,000 cycles at its turn by the test
  build's `pax.turnstall` (KLOCK-FREE-COUNT), to zero with one processor (KLOCK-WAIT-ZERO) and to one waited entry in
  8 exactly (KLOCK-WAIT-SAMPLE); the test build's `pax.waitevery=1` times every wait the first two hold to.

- **A relative wait's deadline is placed from the TSC, not the HPET.** Every relative timeout (FUTEX_WAIT's, a
  relative sleep, poll, epoll and select, a socket's receive timeout) placed its deadline inside the current tick from
  a clock reading, which under a hypervisor is three HPET reads, each a trip out of the guest. The tick now also reads
  the TSC just before its clock reading, and a wait counts the cycles since then at the rate the scheduler measures
  against the clock over its first second, made a little long (into/4096 and 2 us), so a wait can end one tick later
  than before, when its deadline falls within those microseconds after a boundary, and never earlier. The clock still
  answers when CPUID does not say the TSC is invariant, before the rate is measured, and when the count since the tick
  is negative or longer than two ticks. A test build reckons every wait both ways (`pax.tscafter`): TSC-AFTER holds
  2,000 waits at every phase of the tick to no early answer and none more than a tick late, and TSC-AFTER-FALLBACK
  holds the forced fallback (`pax.tscfallback`) to the clock's answers. ~VM-WAIT-COST prints what reckoning a timeout
  adds to a call.

- **A space's resident pages are counted as they change, not walked before each unmap.** `munmap`, a shrinking
  `brk`, `MAP_FIXED` over mapped pages, `madvise`, `mremap` smaller and a truncate's cut each read the process's
  resident set before they lower it (getrusage's peak), as do getrusage, `/proc/<pid>/status` and `stat`, exec and a
  reap. That read walked every entry of every page table in the space, so a small `munmap` cost more the more the
  process held. The kernel now keeps the count in the space's own top-level table, in an entry that is never
  present, and changes it where a user page is mapped or unmapped; the read is one word. A test build given
  `pax.rsscheck` walks the tables at every read and every free and stops on any difference (MEM-RSS-CHECK, over
  every path that maps or unmaps a user page), and VM-UNMAP-FLAT holds a 64 KiB `munmap` with 128 MiB resident to at
  most 1.5 times one with 8 MiB under KVM.

- **The kernel is built by wolf 0.2.48, and a release build takes about a sixth of the time** (wolf-lang#983).
  `kernel/wolf.pin` moves from wolf 0.2.35 to 0.2.48 by archive digest, and lupin, `tests/mkw`'s second machine,
  from 0.1.56 to 0.1.64, 0.2.48's pairing. No kernel source changes. A release build of kmain_console took 1,311 s
  with 0.2.35 and 226 s with wolf-lang 45a566a6, from which 0.2.48 differs only by a memory checker fix and its
  version, alone on one 8-CPU Linux host. Release kernels' `.text` is 0.8 to 1.9% smaller and native kernels' at
  most 0.4% larger; the largest stack frames are unchanged. The programs this compiler also builds (init, the
  installer, the disk and log tools) link its newer hosted runtime: stripped they are smaller, unstripped about
  3.5 MB larger (debug sections), so the installer's ext3 trial root grows from 64 to 96 MiB. `tests/kernel-as`
  takes the pinned release as its assembler-seam compiler, as every release since 0.2.36 can be, and checks the
  refusal with 0.2.35 instead. `tests/kernel-pin.py`, a new check in the plan job, fails when `README.md`,
  `kernel/README.md`, `docs/BOOT.md` or the tour's banner names a compiler other than `kernel/wolf.pin`'s.

- **Private `mremap` no longer holds the kernel lock while it searches or moves pages** (#777, #957).
  The address space's own lock protects the operation. The kernel checks reservations and file mappings
  by their bounds, skips empty page tables, and invalidates old translations in batches before granting
  access at the new addresses. File and shared mappings and a vfork child keep the locked path.

- **The test build's lock ledger counts the thread exit's retake** (pax#955). `tests/mpx6-smp.d/ledger.patch` left
  `sched.mm_exit`'s wait off the kernel lock unbracketed. Its retake was counted in klock-overtakes' `takes` but not
  in the ledger's `fresh`, and the exiting processor's ledger hold stayed open across time it did not hold the lock.
  The patch now brackets it as sched's other retakes are. A new row, LEDGER-BRACKETS
  (`tests/mpx6-smp.d/ledger-patch.py`), fails when any give of the lock for a call, or any retake, in the test
  build's kernel is not bracketed (9 of 9 here). The shipped kernel is unchanged.

- **A working kernel can finish an interrupted confirmation at its next boot hook.** After the menu
  switch the hook checks the full measurement of the running image, finishes the receipt and removes
  the spent attempt count without writing the boot menu again. Plain sync cannot confirm a candidate.

- **An interrupted rollback no longer reopens the failed kernel trial** (#958, #959). When the previous
  kernel is already the default, sync finishes the verified rollback record before considering another
  trial. It also finishes the log and counter cleanup after a cut. A different root partition or package
  generation refuses the pending change without rewriting the menu or receipt. An interrupted confirmation
  needs a separate check; sync reports `confirmation-pending`.

- **A metadata block that cannot be read answers EIO, never "not there"** (pax#926). On a plain ext2 or ext3
  volume, a directory block, a block of a directory's or a file's map, an inode table block or a group descriptor
  block that failed to read was taken for an answer: a lookup answered ENOENT, a create added a second entry of a
  name already there, a listing ended early, rmdir removed a directory with its files still in it, a rename left a
  moved directory's `..` naming its old parent, getcwd answered ENOENT, read and pread answered 0 bytes with no
  error, an exec answered ENOEXEC, readlink handed back stale bytes, and truncate and a hole punch answered 0 having
  skipped what they could not read. Each now answers EIO, as extent volumes already did. A hole still reads as
  zeros, the end of a file still answers 0, and a name that is not there still answers ENOENT. A truncate whose
  map cannot be read changes nothing when the block is a tree's top, and keeps the size when it is deeper (the
  blocks freed before it read as holes; the rest stay allocated until `e2fsck -f`). Rows: tests/mpx6-ext2 E16
  (tests/mpx6-ext2.d/metaread.py).

- The installer labels ext3 as the default and ext2 and ext4 as previews.
  The questions are unchanged. The explicit
  `--ext4-preview` uses a 512 MiB EFI partition. Rescue selects the
  extent mount type; boot configuration and upgrade staging preserve
  the installed profile and refuse an inconsistent root.

- **A disk that refuses writes no longer takes the other disks down** (pax#923). A write that failed stayed in the
  block cache until a write of it succeeded, so a disk that never accepted writes kept them for good; once they were
  the whole cache (2 MiB of plain writes, or a 3 MiB shared mapping copied in each flush), every read on every disk
  failed and nothing recovered before a restart. Now a write refused for three flusher turns (about 15 s), or sooner
  when no buffer can be had, is given up: `block: vda: N blocks given up, their writes lost (the disk refuses writes);
  M since boot`, and `io-given-up vda M` in /proc/pax-cpus. Only a block the disk refuses on its own is given up:
  the blocks written with it are written alone first, and land. Every later fsync, syncfs, msync and sync of that volume
  answers EIO until it is unmounted (Linux reports such an error once to each open file; PAX keeps no error a file,
  so it reports it every time), and the volume is never marked clean. A refusal that clears within the three turns
  loses nothing: the cache writes a refused block again once on its own, so it lands even on a volume whose journal
  has failed, and the syncs retry it too. An ext3 volume's journal keeps its log for the next mount. If a block of the file system's own
  metadata is given up, the volume becomes read-only until it is unmounted, and the log names the block and its kind
  (Linux's nearest is the errors=remount-ro mount option). Rows: tests/mpx6-ext2 E15
  (tests/mpx6-ext2.d/giveup.py, mapped.py).

- **Rescue stays on the last confirmed kernel and archive during a trial.** A new default no longer makes the
  rescue entry depend on a kernel that has not completed a boot. A missing or changed pair refuses the trial.
  After confirmation the next sync refreshes rescue. The installer tests check the kernel booted from rescue
  on both firmwares, including a separate signed package test on a non-running ext3 target.

- **A file block that cannot be read no longer stops the machine** (pax#652). `sendfile` (onto /dev/null, a pipe,
  the console, a file, a block device's node or a pty), `copy_file_range` and `splice` from a file asked again for
  a block that could not be read (a disk error, or a block pointer past the volume's end) and never returned, with
  the kernel lock held; so did the kernel's own exec of init= or a program of /etc/pax-run with such a page. Now
  each copy answers what it copied before the block, or EIO when it copied nothing, and the exec is refused: `user:
  exec <path>: refused: the file could not be read`, the file offset on the next line. Rows: tests/mpx6-ext2 E14
  (tests/mpx6-ext2.d/spin.py) and SPAN-ZERO.

- **A futex wake checks only one list of waiters.** The scheduler used to
  scan all occupied slots for each thread it woke, even scanning them
  all to find nobody. It now checks a single hash bucket in arrival
  order, matching both the word and the bit mask. The kernel lock still
  covers the check and the wait. The list uses existing scheduler storage.

- **Writes through a shared file mapping reach the disk within one flush** (pax#912). The 5-second flusher ran
  only while a block in the cache was dirty, and a write through a `MAP_SHARED` writable mapping dirties none: its
  page is copied to the cache only by a sync. With nothing else written, such writes waited for `fsync`, `msync`
  with `MS_SYNC`, `sync`, an unmount or the halt, and a power cut lost them however old they were, mapped or
  unmapped. The flusher now also runs when a file holds such pages. Its cost, until pax#136: while a file stays
  mapped shared and writable, each flush writes every page the mapping has touched again, written since or not
  (a 1 MiB mapping writes at least 1 MiB a flush). A writable mapping never touched, or a file once unmapped and written, costs
  nothing. Rows: tests/mpx6-ext2 E13 (tests/mpx6-ext2.d/shared-cut-row), each a power cut at a flusher wake-up.

- `paxext2 --ext4-root` writes an ext4 volume with a 16 MiB journal and
  indirect directory maps so PAX can grow the installed directories. It
  rejects undersized final groups. Existing ext2 and ext3 output is unchanged.

- **A required mount that fails is said, and nothing is written in its place** (pax#599). A line of /etc/fstab
  with no disk (and no `nofail`), a disk whose mount fails (`nofail` or not: it excuses only a disk that is not
  there) or a line refused by name used to leave its mount point a directory of the memory, or of the disk `/` is
  on, and programs wrote there unawares: the files were lost at the halt, or hidden once the disk came back. Now
  the kernel says one line for each before the first program, at the error level, so `quiet` does not hide it;
  /proc/pax-fstab gives every line's outcome; and the point is guarded: every lookup and every change at or below
  it answers EIO, it lists as empty and cannot be removed or renamed, until a mount over it (root's repair). login
  says the same line to an account whose home is below such a point and starts no session for it while an account
  that can repair the machine can log in (root, or a member of group sudo whose home is not below the point); when
  none can, its session starts at `/` with HOME=/. A mount refused after a disk read
  failed now answers -EIO, not -EINVAL. Rows: tests/mpx6-ext2 E12 (tests/mpx6-ext2.d/home-fail.py).

- **fsck.ext2 uses less memory on large, lightly populated volumes.** It keeps inode state by group, reads each
  empty inode table once instead of three times and reuses the indirect blocks that map a journal. The capacity
  tests measure memory and reads at the formatter's density through 4 TB, and check a repair in the last group
  of a 16 TiB volume. Set `PAX_FSCK_LOCAL_BIG=1` to run the largest dense case and the repair boots on PAX.

- A large file read that exhausts its 256 waits can now read up to 32
  consecutive missing pages at a time on AHCI disks with 4 KiB ext2 or
  ext3 blocks (never on an extent volume). These requests still hold the kernel lock. A failed batch
  leaves the ordinary reader to find the readable prefix one page at a
  time.
- When concurrent reads fill the block cache, a read can now wait off
  the kernel lock for its disk to free a buffer instead of reading the
  missing window one block at a time under the lock. The 256-wait limit
  is unchanged. Optional read-ahead does not delay the caller.
- **A process still writing at the end is given its grace again** (px160, pax#849). The end gives the processes
  left 2 s after SIGTERM before SIGKILL, counted in timer ticks actually delivered, so the time a process's last
  writes spend waiting on a slow disk is not counted against it. That held while a disk was waited for with
  interrupts off. Since pax#849 a write's or a sync's disk wait runs off the kernel lock with interrupts on, where
  ticks are delivered, so a daemon syncing on SIGTERM to a slow disk was killed before its file was written. The
  end now takes out the ticks delivered while some processor waited for a disk off the lock (kernel/block's
  `disk_ticks`). The 30 s bound by the clock is unchanged. Rows: tests/mpx6-root R12 and R13.
- A futex call no longer waits for a sibling's mapping operation with the
  kernel lock held after four retries. Calls that use the same retry also
  wait off the lock and respect the first waiter's reservation. A live
  caller still blocked after ten seconds triggers a kernel panic, as for
  a thread exiting with a busy address space.
- **Woken threads run sooner, and a sleep ends at the first tick past its deadline** (pax#852). A 1 ms sleep took
  two tick boundaries (19 ms) because its deadline was rounded to the tick after the next one. Every timed wait now
  ends at the first tick at or after its deadline, measured from the clock inside the current tick (kernel/timer's
  `after_ns`): nanosleep, clock_nanosleep, poll, epoll_wait, a futex's, a datagram receive's and the console's first
  VTIME wait. A thread woken by its deadline or a futex used to join the run queue's tail, behind every ready thread.
  Now it joins the head as urgent when it is a process's thread that waited a tick or more and ran under 1 ms before
  waiting; one that computes longer keeps the tail, and the existing starvation bound covers urgency as a whole,
  now counting a wait only when urgent threads took a turn for each running processor in it, so neither a stretch
  the host did not run the machine nor a waker's own turn bounds anything. An
  urgent wake that finds every processor busy now interrupts exactly one: the one whose thread, not itself urgent,
  has run longest. Before, it waited for some processor's tick. Rows: tests/mpx6-smp's wake kind (SLEEP-TICKS,
  WAKE-DISPATCHES, URGENT-RESCHED), counted by the test build's hooks in kernel/sched.
- **The kernel lock is fair** (pax#851). It was a test-and-test-and-set word: every waiter tried its exchange
  whenever the lock read free, so one processor's entry, a tick's included, could lose any number of races in a row
  with interrupts off. kernel/klock now hands out tickets: an entry draws one and claims the lock only on its turn,
  and a release moves the turn on before it frees the lock. An entry is overtaken at most once by each other processor,
  so with N processors it waits for N - 1 holds at most. The lock's word and its depth keep their meaning, and a
  processor that holds the lock still nests without a ticket. A turn left unclaimed for 200,000 TSC cycles (50 us at
  4 GHz) is passed over by the next waiter, and the processor that missed it draws again. On bare metal that takes an
  SMI or an NMI; in a guest with more virtual processors than host CPUs it stops a waiter the host is not running from
  stalling every processor. `pax_klock` grows to two 64-byte lines: the ticket words sit in the second, which the
  waiters read. tests/mpx6-smp's KLOCK-OVERTAKES counts, at each fresh acquisition in the test build, the
  acquisitions others made since that entry's first look, with a getppid thread on every processor, and wants at most
  15 at 16 processors.
- **No copy waits for its own space's memory word under the kernel lock** (pax#850). A thread's copy to or from its own
  memory took its space's mm word under the kernel lock and, when a sibling's `mmap`, `munmap`, `mprotect` or `brk` held
  it off the lock, spun there with interrupts off: every other processor's entry, ticks included, waited behind it for
  the length of the sibling's call (pax#850: a 32 MiB `mmap` beside a sibling's `clock_gettime` stalled a 16-processor
  desktop machine up to 57 ms at a time). pax#650 gave stat, open, a regular file's copies, faults, futex, clone, exec
  and a few calls of a thread's start a retry off the lock; every other system call now passes a gate first
  (kernel/sched's `mm_gate`): while another processor holds the word, the lock is given back and the gate waits for that
  processor off it, then looks again, taking nothing across the wait. Once the word reads free no take of it under the
  same hold can wait, so the call's own copies run unchanged. A signal's delivery and a fault's end pass the same gate.
  `exit_group` does not: a group's end is made in one hold of the kernel lock, as before, so a sibling still waiting off
  the lock for the word is ended before it copies, and the end's own takes of the word wait under the lock for one call
  in flight. A file's cut no longer takes every process's word, only those of processes that map the file. Three
  cross-space takes still wait under the lock, and only while that other process's sibling is inside such a call:
  ptrace's PEEK/POKE and /proc/<pid>/mem, /proc/<pid>/status and stat of another process, and a cut of a file the other
  process maps. tests/mpx6-smp's MM-SPIN-UNDER-KLOCK counts the waits for a busy mm word under the kernel lock while a
  sibling maps 32 MiB beside a thread's clock_gettime, gettimeofday, pipe, poll, a pty's ioctl and nanosleep calls, and
  wants none.
- **The image carries the package repository's trust root.** Both variants ship `/usr/share/paxage/pax.root.json`,
  0644, root's: version 1 of `https://pkg.lupp.us/pax/`'s root metadata, 2,305 bytes, sha256 `c770e228…b0f3` (the
  fingerprint paxage publishes apart from the repository), expiring 2027-11-24. The file is committed whole as
  `user/paxage-root/1.root.json` and pinned by `user/paxage-root.pin`, so an image build fetches nothing more.
  `tools/distribution-root` refuses it unless it is the pin's digest and size, and `/etc/pax-release` gains a
  `paxage-root` row. Nothing in the image reads it yet; it is the file `pxg init --pinned-root` takes. Rows:
  `tests/distribution`'s `image-paxage-root-*` on the packed image, and `tests/pax-release` R8-R10 (the pin against
  the published fingerprint, the packed copy, and the refusals).

- **The image's `pxg` is paxage v0.3.0.** `user/pxg.pin` moves from `1ee4cf54` (v0.2.1) to `ed35fd52` (v0.3.0, with its own wolf 0.2.44, lupin 0.1.63 and std pin); the archive digest is `821bc365…`. `/bin/pxg --version` reads `paxage 0.3.0 (pxg; …)`, and `/bin/pxg --help` now lists `verify --unowned` and `trust reset`. The installed-root rows expect the new version line and gain a `--help` row holding the exact usage text; `tests/mpx6-install.d/pxg-pin.py --source` reads the version from `src/version/version.lu`, where paxage now writes it once. Live `/` stays refused and ext2 roots stay refused; every other pxg row reads as before.
- **A fresh install's manifest names every file the installer writes** (pax#700). The manifest's rows came from
  the medium's own walk, with `/etc/pax-login` added when absent, so an install from the image's own medium, which
  carries no `/etc/fstab`, recorded no row for the `/etc/fstab` it wrote: the manifest broke its own rule that every
  listed path of the installed root has a row, and an upgrade had no record of the installer's text there. Every
  generated path now gets its `g` row whether or not the medium carries the file, in `pax-install` and in
  `tools/install-manifest`. The install suite also installs from a medium with no `/etc/fstab`.
- **An extent file is written and cut behind the test entry** (X2a, toward a read-write ext4 mount). kernel/ext2's
  `wx_write` writes whole blocks of an extent file and `wx_truncate` cuts one, for the white-box test kernel alone: an
  `ext4` mount stays read-only to every other caller. A block written past an extent's end extends the extent when the
  block after it is free, up to 32,768 blocks, and otherwise goes into a new entry. A full root moves into a new leaf
  and the tree gets one level deeper; a full leaf or index splits at the new entry's place, so appends leave full
  leaves. A write inside an uninitialized extent makes only the written block initialized, the rest still reading as
  zeros. A truncation frees what lies past the size, a leaf left empty and each parent it empties, and an emptied tree
  goes back to depth 0. i_blocks counts data and tree blocks. Each step is one admitted operation of the journal,
  planned whole before anything changes; file data is written through the cache, before the commit that names it.
  4 KiB extent volumes only. Rows: tests/mpx6-journal's WW rows (`--only ww`); notes/ext4-writer.md.
- **An exec's stack promised, backed at its first touch.** Strict commit still charges a program's whole 1 MiB stack
  when it is made, so a touch of it never fails, but only the pages its initial vector fills (one for most programs)
  are backed then; the rest are promised and backed at their first touch. kernel/frames counts the frames promised
  beside the free ones, and every unpromised allocation stops where the free frames are all promised, so memory runs
  out at the same point as before. A promise lives in its space's page table (a leaf with P clear marked PROMISED),
  so a fork's copy charges the promises it copies, MADV_DONTNEED turns a backed page back into a promise, a cut gives
  them back and freeing a space gives back whatever it still holds. An exec'd image's start now takes 1,020 KiB less than
  it did, a fork's child copies the stack pages its parent touched instead of 256, and `/proc/meminfo`'s
  MemAvailable leaves the promised frames out (MemFree does not). tests/mpx6-vm's stack rows compare a deep stack, a
  far first touch, a fork and a vfork child with Linux's answers and fill a 256 MiB guest to the floor;
  tests/mpx6-smp's STACK-SMP-ONCE races a thread a processor over untouched stack pages; tests/mpx2-frames F10 checks
  the floor itself.
  A vfork child may cut its parent's stack, as Linux allows, and the cut gives each page's promise back once.
  One call is refused by name where Linux applies it: mremap of a stack, whose moved or grown pages would not be
  promised (tests/mpx6-vm's STACK-REMAP asks three such calls and finds each named in the kernel's log).

- **A source PAX never uses no longer fails a suite at its apt step** (pax#564). The hosted image ships a source for
  `packages.microsoft.com`; when it answered 403, `apt-get update` exited 100 and `tools/apt-update`, which tries
  again only after a stall, ended the job before anything of PAX ran (four jobs in three pull requests on 12-10 and
  12-11 alone). Every package a step installs is Ubuntu's, so before it updates, `tools/apt-update` now moves each
  file in `/etc/apt/sources.list.d` that names only sources outside Ubuntu's archive to
  `sources.list.d.pax-unused`, naming it in the log; a file naming any Ubuntu host or the image's mirror list stays,
  and a failing Ubuntu source still fails the update. `tests/apt-update-selftest` holds both (U8, U9).
- **ligature at `38f080e7` on the dev image** (`user/ligature.pin`). The pin moves from `8594073c` to ligature's
  trunk, which takes wolf's stable layout line (`.text.wolf` in name order, `.wolf.cold` on whole pages), writes no
  provenance unless a link asks for it (`-Wl,--provenance=sidecar|embed`), names its linker in every output's
  `.comment`, and accepts `-Wl,--strip-debug` and `-Wl,--strip-all`. Its toolchain pin is unchanged (wolf 0.2.38,
  lupin 0.1.60, std `d4a4d4ca`), and `tools/mkligature` builds it the same from two checkouts:
  `ligature ca951fc3… 2393304`. Hello's link on 6.9's dev image under KVM takes 0.26 s at 2048 and at 4096 MiB,
  the least of seven, against 1.38 s at the old pin and 0.07 to 0.08 s for lld, and peaks at 96 MiB. ligature stays
  an opt-in beside lld: the default linker, `cc` and `ld.lld` do not change.

- **execve takes what Linux takes** (pax#718). A new program may be given as much as Linux gives it at the same stack
  limit: its strings with their NULs, eight bytes for each pointer the caller passed and the filename with its NUL, at
  most a quarter of the stack limit (262,144 bytes at PAX's 1 MiB; never under 131,072, never over 6,291,456), each
  string at most 131,072 bytes with its NUL, with no count limit but that total; through a `#!` line the rewritten
  strings at the caller's pointer count and the filename once more. That is the number a C library's
  `sysconf(_SC_ARG_MAX)` already reported; until now PAX took a quarter of it (65,536 bytes, 4,096 strings a vector), so
  `xargs` and `find -exec … +` built lines PAX refused. One difference, on purpose: below a 256 KiB stack, which PAX
  does not offer, Linux takes a vector its stack cannot hold and the program dies after exec, and PAX refuses it at the
  call. The strings go straight from the caller's memory into frames this processor's exec context owns, a page's part
  at a time (`pax_scan_nul` finds the NUL, one copy moves it), and only the frames the bytes reach are taken: two for a
  small exec where seventeen were. `tests/mpx3-args` runs a freestanding probe (`user/elf/argprobe.c`, no C library)
  and `user/elf/argmax-libc.c` on PAX and on the host's Linux at one absolute path and a 1 MiB stack limit and holds
  every answer equal: the most argv, envp, a long path and both `#!` shapes take, one byte or one string past each, a
  string at a page's edge, and the C library's ARG_MAX; every program started checks every byte it was given against
  a hash. tests/mpx6-smp's exec census and rows read the new shape.

- **A Launchpad outage no longer turns the disk suites red** (pax#699). The fdisk and libfdisk1 that
  `user/disktools.pin` names have left archive.ubuntu.com's pool, so every job that ran `tools/disktools` fetched
  them from Launchpad alone, and on 2026-12-08 its outages stopped unrelated runs before any row ran. Every job that
  reaches `tools/disktools` now restores `.pax-cache/disktools-*/debs` from a cache keyed on the pin's digest, so a
  pin is fetched once and a new pin is a new key. Only the packages are cached, never their unpacked tree, and
  `tools/disktools` still hashes each against the pin before it unpacks one. `tests/ci-caches.py`, in the plan job,
  finds the jobs that reach the tool (through the scripts that call it) and holds each to the step.

- **A suite for what memory costs a process** (`tests/mpx6-vm`). One freestanding probe (`user/elf/vmprobe.c`, no C
  library, so its counts are the kernel's alone) reads on PAX and on the host's Linux the free memory a fork's child
  and an exec'd image take at their start, what an anonymous mapping costs at the call and at its first touch, and
  what many map-and-unmap rounds leave behind. It gates that every row runs on both kernels, that free memory
  returns to where it began, and that what an exec'd image's start takes is today's count exactly (1,148 KiB for the
  probe, every page of the image and the whole 1 MiB stack backed at the call), so a change to it re-cuts the count on
  purpose. A firmware leg that never booted fails, unless the suite skipped it and wrote why. The other figures,
  among them an exec'd image's stack faults at 0 and 64 KiB, are printed beside Linux's, the baseline for
  copy-on-write fork, mapped exec and demand-zero memory. On trunk a fork's child takes all of its parent's touched memory at once (1,148 KiB plus
  1 MiB a MiB), an exec takes all of its image whether it is touched or not, and 3,000 rounds of a 64 KiB mapping
  leave 96 page-table frames held until the process ends; Linux's child and exec'd image take none at their start.

- **Mid-call waits off the kernel lock, and exec's memory built off it.** A call that finds its space's mm word busy
  partway through now waits for it off the kernel lock, from one shared retry in kernel/sched (`mm_restart`): only the
  caller's identity (thread, leader, space owner, CR3, trace epoch) crosses the wait, and a caller whose identity
  changed meanwhile is refused before any effect. Stat and directory calls, regular-file copies, open's path input,
  page faults, futex, clone and the usage snapshot wait this way; file-system work itself stays under the kernel lock.
  Exec runs in three phases: a locked prepare checks the ELF and copies its bytes and the arguments into the calling
  processor's exec context (kernel/execctx, 4 KiB a processor, and up to 17 frames of arguments while an exec builds);
  the new space is built off the kernel lock under that context's own word; a locked publish revalidates the caller
  first. kernel/tlbmail holds the mailbox mechanics below the shootdown and the test words. notes/mm-contexts.json
  declares every mm access context (MM-CENSUS (f)); MM-MIDCALL-OFFLOCK, MEM-RESTART and the new execspace kind check
  the runtime, and FS-CENSUS (d) walks every place that gives the kernel lock for a call.

- **Bounded range shootdowns.** Range unmaps and permission changes collect up to 256 consecutive pages per
  request, retaining removed frames until every target answers. Small ranges invalidate each page; larger user
  ranges reload CR3, while kernel mappings keep per-page invalidation for global entries. The fixed processor-local
  lists reserve 256 KiB. Stack and process-area teardown use the same delayed-free rule without moving scheduler
  metadata off the kernel lock. BATCH-LAYOUT checks storage, MEM-SHOOT-BATCH checks request counts, and MEM-TLB
  checks the last page across range and chunk boundaries for both unmap and protection.

- **An install from a dev or release stick boots to the console login** (pax#655). The installer wrote the installed
  `/etc/pax-run` (`/bin/login`) and `/etc/pax-login` only when the source tree carried `/etc/pax-live-login`, the live
  medium's adapter. The dev and release images carry none, so an install from either kept the image's own
  `/etc/pax-run`, a root shell: every boot came up as root with no login, and `/bin/init` never ran, nor its boot
  hooks, so burrowd made no host key and never started. An install now writes both for any tree carrying `/bin/login`
  (every image) or the live entry; a tree with neither keeps its own `/etc/pax-run`. An install already made this
  way is put right by `pax-install --upgrade`, whose manifest names that text as the installer's, or by writing
  `/bin/login` and a newline into `/etc/pax-run`. `tests/mpx6-install`'s prepare rows hold the dev, live and no-login
  trees, and its readback holds the rule.
- **pax-boot keeps the EFI partition at the root's kernel and Limine.** On a root composed from packages, the kernel
  (`/usr/lib/pax/kernel/VERSION/pax`) and Limine (`/usr/lib/limine/`) are ordinary package files, and the EFI
  partition is derived from them. `pax-boot sync` copies a new kernel under a new name, replaces `BOOTX64.EFI` when it
  changed, then replaces `limine.conf` in one step and only then removes what the new configuration no longer names,
  never the running kernel's file. The configuration names the new kernel as the default and the previous one (the
  last the boot hook confirmed) after it. `status`, `confirm`, the boot hook and `bios-install` come with it, and
  `paxfat` gains `remove` (the entry, then its long-name slots, then its clusters) and `free`. Rows:
  `tests/mpx6-install --only pax-boot` (PB0-PB19) and the boot rows PBK1-PBK2 in its ci phase;
  `tests/mpx6-disktools`' FAT rows hold `remove` and `free` against mtools and fsck.fat. docs/BOOT.md, "The boot
  partition kept by pax-boot".
- **A rescue entry on the boot partition.** With the `pax-rescue` package on the root, `pax-boot sync` adds `PAX rescue
  VERSION` after the kernels: the rescue kernel with the rescue archive as its module and no `root=`, so nothing of
  the installed disk is mounted. `tools/mkrescue` builds the archive (pelt, a boreutils subset, `fsck.ext2`, `pxg` at
  `user/pxg.pin`, `paxfat`, `paxgpt` and the new `pax-rescue`, whose banner names the disk and the repair's steps and
  whose `mount` and `umount` put the root at `/mnt/target` for `pxg rescue`). Two kernels and the archive must leave 8
  MiB of the partition free. Rows: PBR1-PBR4, PRT1-PRT2, PRS1-PRS2 and the boot rows PBRK1-PBRK2 in
  `tests/mpx6-install`. docs/BOOT.md, "The rescue entry".
- **A new kernel boots on a counted trial.** `pax-boot sync` puts `pax.trial=3` on a new default kernel's entry and
  makes `/var/lib/pax-boot/attempts`; the boot hook's `confirm` ends the trial. Under the word the kernel counts each
  boot in two CMOS bytes below the stage marks (0x76-0x77, under the marks' rules; the marks' eight keep version 1)
  and, once the root is mounted, in the attempts file; a fault restarts the machine instead of halting it; the third
  attempt's one program is `pax-boot rollback`, which makes the previous kernel the default again and logs why, then
  the machine restarts; a kernel that fails before its disk is readable halts at its fourth boot on one line naming
  the "(previous kernel)" entry. `pax-boot status` names the trial. Rows: BT5 and the trial rows BT1-BT4 and BT6
  (`tests/mpx6-install --only pax-boot-trial`, with `pax.panicat=STAGE`, a word only `tools/build-kernel
  --test-words` kernels act on). docs/BOOT.md, "The counted trial".

- **A journal's recovery reads its log once** (pax#632). The replay that checks the whole committed log before its
  first write read the log's header blocks six times: the end scan, then the revocation count, the revocation set,
  the target check, the copy walk (which read each descriptor twice) and the apply. The end scan now keeps a map of
  what it read, 8 bytes a log block for the recovery, and the later walks read the map. They read again only
  revocation blocks, once per revocation part, the watched layout blocks' copies and the tags written home. On a log of
  3,000 one-block transactions the recovery reads about 12,000 blocks where it read 45,000, and on JP-recover-time's
  23,300 tags about 23,400 where it read 23,900. Nothing else changes: the checks, their order, the refusals, the
  apply, the lines. A map frame that cannot be had refuses the recovery by name, -ENOMEM, nothing written and the log
  kept. Both the ext3 mount and the ext4 mount's recovery read this way. Rows: tests/mpx6-journal's JP-reads and
  XJ-reads, each recovery's own device reads against the log read once; notes/replay-reads.md.

- **A copy onto ext2 no longer writes zeros** (pax#647). `sendfile` and `copy_file_range` into a regular file copy
  the source span by span, and a span of a file on a volume is an address in the block cache, good only until the next
  block is asked for. The destination's write asks: its new block and the bitmaps it takes. Under write-back, ext2's
  metadata waiting for its ordered write can fill the 512-buffer cache, as untarring into hundreds of directories
  does. Then the clock hand had one or two buffers to give, and could give the source's own buffer to the destination's
  new block, which zeroed it before the copy. Files came out zero throughout, or zero from offset 0 to the source's
  4 KiB block boundary, in whole 512-byte units. The running system read the same zeros, and so did the disk after a
  clean stop. BusyBox's `tar -x`, `cp` and `mv`, and boreutils' `cat` and `cp`, copy this way. ext3 was spared by
  its commit at 128 blocks, which keeps the cache from filling. Each span of a volume's file is now copied to a page of
  the processor's own (kernel/scratch's COPY, taken at its first use) before the write. Writes from a program's memory,
  reads, and copies into a pipe, a pty or the console never held such an address. Rows: tests/mpx6-ext2-cache's
  copy, tar and copy3 boots (6,000 files round-robin into 600 directories by `copy_file_range`, `sendfile`, BusyBox's
  tar and, as a control, `read`/`write`, on ext2 and on ext3; each file read back in the guest, C6, and on the disk,
  C7); tests/ci-plan's route from kernel/files to that suite. The tar boot runs when `--rows` names it.

- **The static Limine installer is built from PAX's cache**. `tools/fetch-limine` keeps the pinned Limine archive at
  PAX_CACHE/limine-<version>.tar.gz, held to boot/limine.pin's digest, and reads it again for any later stage, so it is
  downloaded once a cache; `tools/fetch-limine --archive` prints that archive and stages nothing. `tools/mklimine-static`
  seeds its private stage (a static build of Limine's host tool) with it, so it no longer downloads Limine on every
  call whatever the cache holds. Rows: tests/mpx6-disktools D-LIMINE-CACHE
  (a front for curl around mklimine-static, once PAX_CACHE holds the archive: nothing read from the network).

- **An ext4 mount recovers its journal** (pax#645). A volume whose journal needs recovery (needs_recovery set, or the
  journal's s_start set, as Linux's jbd2 reads it) is no longer refused for an offline check. The ext4 mount lets it
  go and runs the extent replay on it: the whole log checked before any write, the barrier, the apply, needs_recovery
  cleared. It then mounts the volume again from fresh reads, read-only as before. A read-only ask recovers too, as
  Linux does: a read-only mount may write the journal's recovery, and nothing else. A disk that reports itself
  unwritable is refused by name before any write, -EROFS. A damaged log is refused by name with EUCLEAN, nothing
  written and the log kept. Orphan lists, recorded errors and unclean volumes stay refused, and their offline line no
  longer says the code recovers none. Rows:
  - tests/mpx6-journal's XJ rows: the ext3 replay rows through the ext4 mount, a read-only disk, an orphan list;
  - tests/mpx6-ext2's XR rows: J-needs_recovery and J-s_start recovered to the bytes predicted, and a root with a
    committed log;
  - notes/ext4-recovery.md.

- **The games built from PAX's cache**. `tools/mkgames` fetches lair at a row's engine commit once, through
  `tools/fetch-retry`, into a bare repository in PAX_CACHE, and each game's own `tools/fetch-lair` takes it from there
  (its `LAIR_GIT`, still refusing any commit but the pin); and it fetches the engine's wolf and lupin archives once,
  through `tools/fetch-retry --url`, into PAX_CACHE, named and held to their digests as the engine names and holds
  them, and the engine's `tools/fetch-toolchain` takes them from there (its `LAIR_ARCHIVE_DIR`, checked again). A
  games build on an empty cache reads 10 sources from the network instead of 16, and a second build 3 instead of 12;
  the 6 fetches with no retry become 3. The 3 left are wolf-std, which the engine fetches once a game with no local
  source (lair#44). No game, engine or binary changes. Rows: tests/mpx6-games G0 fetches (fronts for curl and git
  around mkgames: each source read once at most, the engine and its archives from PAX_CACHE);
  tests/fetch-retry-selftest R9 (mkgames is its 25th site).

- **The file system's call-scoped words are each processor's (SMP stage 3, before any of it leaves the kernel
  lock).** Eleven groups of words that belong to one call were one set every processor shared: the path a call copies
  in, the fd/ entry its walk followed, the request record a disk is handed, raw I/O's bounce frames, the partition
  table reader's position and sector frame, `/proc/partitions`' sink, the disk, device or controller a driver has
  selected, and the name or label ext2 hands back. Each is now the calling processor's (kernel/scratch, 1 KiB a
  processor; `pax_kbuf` 8 KiB a processor), and ext2's write-span memo is a parameter of `wrote`; the partition
  table reader's sector frame is each disk's, taken at boot. Nothing leaves the lock and no call behaves
  differently. `.bss` grows by 576 KiB, and the frames free at boot fall by 151. tests/mpx6-smp's new static row,
  FS-CENSUS, holds every item of the file system's shared state to its line and guard in notes/fs-census.tsv; it was
  red on exactly these 26 items before they moved. notes/smp-fs-scratch.md says more.
- **The games at their current commits, on one engine**. pack d6fd1ffb, cub 16c42302 and trail b51d854d, all on
  lair a3d39ae2 (wolf 0.2.42, lupin 0.1.63), replace pack 27848095, cub 6a1db765 and trail 24099a81 on three older
  engines; every game binary changes. The engine fetches its toolchain through a download retried through any error
  and bounded in time, and `tools/mkgames` now refuses an engine whose fetch is not (the old ones were not: GitHub's
  HTTP 618 stopped a build). cub gains its saves list and main menu, 25 score parts (its WAVs, about 88 MB, written at
  each start; silent on PAX, which has no player) and new areas; trail gains its scatter and carry-away scenes and
  measures U+259B, so it is no longer held at its pin. The glyph list grows to 273 code points, all already in the
  font. `tests/mpx6-games` states the keyboard each game negotiates (cub asks for the kitty keyboard protocol and
  PAX's console gives no answer; pack and trail ask nothing) and types cub's own start to its title (G7). Rows:
  tests/mpx6-games (G0-G7), tools/mkgames; notes/games-lair-a3d39ae2.md.

- **ext3 journal replay checks the whole log before its first write** (pax#604; the sequence wrap is pax#418). An
  ext3 mount whose journal holds transactions now runs the extent path's replay preflight, the one replay both paths
  share: the committed prefix is walked whole, with sequences counted as ordinals across the 32-bit wrap, and only then
  are the barrier qualified, the homes written, the log emptied after a FLUSH and needs_recovery cleared. A damaged log
  is refused by name with EUCLEAN (117), nothing written and the log kept:
  - an unknown tag flag, or a tag whose UUID runs past its descriptor block;
  - a descriptor whose tags end with no LAST_TAG;
  - a target past the volume, below its first data block, or among the journal's own blocks;
  - a revocation block whose count is wrong;
  - a logged copy of the superblock, a group descriptor or inode 8's table block that changes the layout.

  The journal superblock's refusals stay EINVAL and I/O errors EIO. A root refused this way says, before the panic,
  to boot the rescue entry (whose fsck.ext2 reports such a log and writes nothing) or to run e2fsck -fy on it from
  Linux. DELETED tags are now replayed on both paths, as e2fsck replays them. Revocations go into a 65,536-slot set,
  a larger log replayed in parts by a hash of the home block, so no count is refused, and logged layout copies are
  checked as a second walk meets them: no table that ordinary use can fill remains. An empty log writes nothing to
  the journal, so the next transaction starts at s_sequence where e2fsck -fy moves one past; the difference is
  deliberate. The legacy replay is gone. Measured cost: recovering a log of 23,300 blocks in 47 transactions takes
  about 9% longer than the replay it replaces (medians of a paired take, 1.090 on BIOS and on UEFI), from reading the
  log's own blocks again (7 reads a transaction) and from computation during recovery; it grows with the log, and a log
  of 3,000 one-block transactions took about twice as long in untimed single boots. Rows: tests/mpx6-journal's JR
  rows (`--only jr`), JP-root in tests/mpx6-root and JP-rescue in tests/mpx6-fsck; notes/ext3-replay.md.

- **A replay preflight for extent-volume journals, behind a test entry**. An extent volume whose journal holds
  transactions can be recovered through a test-only entry that checks the whole committed log before the first
  home write:
  - every tag and its UUID lie inside their descriptor block, and the last tag carries LAST_TAG;
  - DELETED and unknown tag flags are refused by name;
  - revocation blocks are checked and must fit the table;
  - every target lies inside the volume and is never one of the journal's own blocks or extent tree blocks;
  - logged copies of the superblock, the group descriptors and inode 8's table block may not change the layout.

  The journal map gains a 262144-block bound and a check that no two of its ranges share a physical block. Only
  then are the barrier qualified, the homes written, the log emptied after a FLUSH and needs_recovery cleared.
  Sequence numbers are counted as ordinals across the 32-bit wrap. Any error is EIO with the log kept. An `ext4`
  mount still refuses a journal that holds transactions, and the ext3 replay is unchanged. Rows:
  tests/mpx6-journal's WXR rows (`--only wxr`); notes/w1-replay.md.

- **Bounded admission for extent-volume transactions, behind a test entry**. The journal of an extent volume can
  admit one whole metadata operation at a time: the caller plans its distinct blocks, frees and groups; admission
  refuses with EFBIG past 128 distinct metadata blocks, 256 revocations or 64 guarded groups (alone, or with the
  running transaction once its previous complete transaction is committed), with ENOMEM when the cache cannot hold
  the operation's peak beside what other volumes hold plus 16 spare buffers, and otherwise pins every planned buffer,
  makes the spare ones and takes the guard snapshots before anything changes. Changes go only through the token it
  hands back; a commit asked while an operation is open writes nothing; misuse after a change aborts the journal.
  A freed block joins its group's guard bit by bit. The buffer cache gains a reservation pin that nothing before
  this sets. Only a white-box test kernel reaches it: an `ext4` mount stays read-only and a read-write remount
  stays EROFS. 4 KiB blocks only, a stated limit of this first profile. ext2 and ext3 are unchanged. Rows:
  tests/mpx6-journal's WX rows (`--only wx`); notes/w1-reservation.md.

- **ext3 journals in any number of pieces** (pax#609). A mount kept a journal's contiguous pieces in a 64-entry
  table and refused the mount past it, at every mount. mke2fs maps an ext3 journal with indirect blocks placed inline,
  so its default journal is in 67 pieces at 32 GiB and 265 at 128 GiB, and no mke2fs-made ext3 volume of 32 GiB or more
  mounted. The runs now live in frames taken as the mount's walk fills them: 85 in the frame the table had, then 170 a
  frame through an index. A journal block is found by binary search. The same walk records the journal's footprint,
  every block inode 8 holds with its indirect blocks, as sorted extents, so "is this the journal's block" covers the
  map's blocks too. A journal past 87,040 pieces is refused by its count, with what to do (`a journal in N pieces, more
  than kernel/journal keeps (87040): recreate it …`). The walk reads each indirect block once and the pointers in it
  in turn, not `bmap` for each journal block, which cost a 1 GiB journal about 147 ms at every mount; it now costs
  about 5 ms over PAX's own volume, and JP-runs-cost-1g holds it to its predicted band. PAX's own volume mounts in
  0.4 ms rather than trunk's 1.7, and its one-run journal costs the frames it did. An ext4 volume whose journal is in
  more than 64 pieces, which trunk refused by name, now mounts read-only like any clean extent volume (tests/mpx6-ext2's
  XR-journal-runs rows replace XR-state-journal_runs). New rows in
  tests/mpx6-journal (`--only jp`) mount each case by mount(2) from a second disk, and JP-layout holds the run frame's
  and journal record's owners apart from the source's own constants. notes/ext3-runs.md says more.

- **brk, mmap, munmap and mprotect run off the kernel lock (SMP stage 3a, the second unit).** Each address space has
  its own lock word, the mm word, kept in its owner's process area and found from the calling thread through any
  chain of vfork parents. Every mm word is taken by the kernel lock's holder, so at most one processor ever waits
  for one. kernel/user's dispatch takes the caller's word, checks that the call still means something (the thread
  not ended in place, its space still its word's), and for `brk`, a private anonymous `mmap`, and `MAP_FIXED`,
  `munmap` and `mprotect` over plain ranges gives the kernel lock back for the call. The call then runs under the mm
  word alone, with interrupts off, and the kernel lock is taken again after the word is given back. `mremap`,
  `msync`, `madvise` and file mappings stay under the kernel lock, holding the word.
  - kernel/frames hands out and frees frames under a frames word of its own, the innermost.
  - Shootdowns are asked one at a time under a shoot word. Whoever spins for an mm word or the shoot word answers its
    own shootdowns as it spins (`tlb.lock`), as the kernel lock's spin does, and kernel/vm's per-page loops answer
    too, so a long call off the kernel lock never holds another processor's shootdown past its bound.
  - Every other reader or writer of a space's user pages (copies to and from user memory, faults, futex keys, ptrace,
    `/proc`, fork, exec, exit) takes the space's word first. MM-CENSUS checks this statically, call by call.
  - A shootdown's requester waits past its bound while the target holds the kernel lock, since that target is busy in
    a call that ends, not dead. A wait past the bound is said once (`tlb: a shootdown waited C cycles for cpu K, busy
    under the kernel lock`). A target that holds no kernel lock and does not answer in time still panics.
  - The end, and a panic, stop a requester that is waiting: it answers its own STOP and counts a stopped target as
    answered.
  - The test kernel's lock ledger ranks the new words (mm 16, shoot 17, frames 22) and checks three more rules: no
    thread switches holding a word; no user page table is written without an mm word recorded for its space; and no
    runtime allocation is made without the kernel lock.
  - tests/mpx6-smp's new `memory` kind, at 2 and 16 processors, holds the calls to their results:
    - MEM-FRAMES-EXACT: churners stamp every page, and free memory after the churn is what it was before;
    - MEM-BRK-ONE: two threads race brk;
    - MEM-TLB: a reader faults after its sibling's unmap;
    - MEM-VFORK: a vfork child's brk takes its parent's word;
    - MEM-SHOOT-BUSY: a sibling holds the kernel lock 2500 ms while another unmaps;
    - MEM-END: the end is asked while unmaps are under way.
  - It prints MEM-CONVOY, SHOOT-EXPOSURE and each word's waits. MM-OFF-KLOCK reads the memory calls' share of the
    kernel lock's hold cycles in SMP-BUILD on the test kernel.
  - In the ledger kind, MM-MUNMAP-HOLD holds `munmap`'s kernel lock time a call to three `getpid` holds, and
    MM-KLOCK-USE holds the lock's use under 0.35 of the window at 2. MM-OFF-KLOCK's share there is printed as a named
    miss.
  - `memplain` runs the memory kind without the plants' forcing words. The churn's waits and the convoy are judged
    there, and only printed in the forced boots.
  - Each longest wait names the call it was made in and its holder's call. The build prints LOCK-WAIT, the mm holds by
    call with the mean `mmap` hold, and the lock's use at four jobs: `MISS MM-BUILD-USE` when it is over the
    prediction's 0.5.
  - A memory call no longer waits for its space's mm word under the kernel lock. When the word is busy, the call gives
    the kernel lock back, waits for the holder's processor to give a word back, takes the lock again and tries from
    the start. After four rounds it waits under the lock, as every other take does.
    - The wait reads only the holder's processor record, a count of the mm words it has given back. It never reads the
      word, whose area a sibling's exec moves and a reap frees.
    - A busy word is reserved for its waiter, under the kernel lock. The sibling that just gave the word back then yields
      its next call to the waiter, rather than winning every race for it on a crowded host. Faults, copies and the
      teardowns ignore the reservation, and a stale one is cleared by the next call that finds it.
    - MM-ENTRY-ROUNDS prints the round at which each call got its word. It is red when 1% or more of the calls that
      waited reached the fourth round.
    - MM-ENTRY-OFFLOCK holds the memory calls' spin for an mm word under the kernel lock to under 1% of the memory
      kind's churn. It prints the waits off the lock, their rounds and their fallbacks.
    - Two guards run in the memory kind: MEM-EXEC-WAIT, a sibling's exec while another's call waits off the lock; and
      MEM-VFORK-WAIT, a vfork child's calls through its parent's group's end. The test word `pax.entrygap` widens their
      window in the forced image.
  - The ledger's known hold is now timed at the test kernel's own TSC rate. Its longest holds and waits count since the
    previous read of `/proc/pax-klock`, and each churner names its slowest call (pax#572).
  - The prediction and its falsifiers were written before the first change, in `notes/smp-mm-lock.md`. The ledger
    kind's `munmap` share failed at the first readings (0.09-0.10 against 0.05). The note says why and restates the
    claim.

- **The extent and flag rows on every tier and every leg** (pax#582). tests/mpx6-ext2 ran them on the first
  tier's kernel only, and their four-processor pass on the first leg only, so a run of both tiers and both firmwares
  (CI's trunk push and nightly) took three of eight passes. Each tier now has its own work directory and kernel and
  each leg runs at one processor and at four; the release tier's rows are tagged `<leg>-release`. A new row,
  `XR-PASSES`, says how many of the passes the tiers and legs ask for actually ran, and `--only xr` runs the extent
  rows alone after the build. The merge gate's leg, native BIOS, runs as before.

- **ext4's inode flags on ext2 and ext3 are damage** (pax#549). On a volume without the extent feature, an inode
  carrying EXTENTS_FL (0x80000) or INLINE_DATA_FL (0x10000000) was read as fifteen block pointers. Pinned e2fsck
  calls either flag damage on every inode type (`Inode 14 has EXTENTS_FL flag set on filesystem without extents
  support`, `Inode 14 has INLINE_DATA_FL flag on filesystem without inline data support`, exit 4). Now its name
  answers EIO with `ext2: vda: inode 14: EXTENTS_FL on a volume without the extent feature, i_flags 0x…`, counted in
  the books, and a root or ext3 journal inode carrying one refuses the mount by name (`ext2: refused: vda: inode 2
  (the root) carries EXTENTS_FL …`). Linux diverges, by driver. Its ext4 subsystem answers EUCLEAN for EXTENTS_FL on
  a file, directory, slow link, root or journal (`EXT4-fs error (device vda): ext4_ext_check_inode: … bad
  header/extent: invalid magic`) but reads a fast link carrying it (`readlink` answers the target, no kernel line)
  and ignores INLINE_DATA_FL on every inode, root and journal included. Its own ext2 driver ignores both flags and
  reads every such inode as block pointers, and unlinks such a file read-write. PAX answers EIO in each case and
  writes nothing on a read-only mount. Valid ext2 and ext3 volumes carry neither flag and read as before. Rows:
  `tests/mpx6-ext2`'s XF group, in the extent rows' runs.

- **ext4 extent trees, read-only.** A mount that names `ext4` (`mount(2)`, fstab, `rootfstype=`) reads the extent
  profile: filetype and extent, an optional internal journal, sparse_super and large_file, the classic group layout,
  1, 2 or 4 KiB blocks. Every other feature bit is refused by name, read-only too; a volume that needs recovery, holds
  journal transactions, has an orphan list, records errors or was not cleanly unmounted is refused unchanged with the
  instruction to check it offline, and its journal is never replayed. Lookups walk at most six nodes and check each
  one whole (magic, eh_max the node's room or one or two under it, as pinned e2fsck accepts, entries at most eh_max,
  depth one under the parent, keys in range, extents inside the volume and off its metadata and journal); unwritten
  extents read as zeros; an inode without EXTENTS_FL keeps its block map. A damaged file's read, directory's lookup
  or listing and link's resolution answer EIO, never absence or a short listing; where Linux answers EUCLEAN or
  ENODATA, calls a name in a directory's hole absent, or reads a tree e2fsck calls corrupt for its eh_max, PAX
  answers EIO. The mount is always read-only and writes nothing. A root with no `rootfstype=` keeps today's
  refusal; the unknown-type refusals name ext4 among the types PAX mounts. kernel/journal gains one read-only
  question, whether blocks are the journal's. A mapped page whose blocks cannot be read still maps as zeros, on ext4
  as on ext2 and ext3 (pax#571). ext2 and ext3 asks, their lines and the installer's ext3 default are unchanged.
  Rows: `tests/mpx6-ext2`'s XR group (`extents-row`), with fixtures held to pinned e2fsck and debugfs, files a live
  Linux kernel wrote, and a second pass at four processors.

- **Refresh den independently of the kernel compiler.** The carried source moves from `291011dd` to
  `a131d645`, selecting den's own released wolf 0.2.41, lupin 0.1.63 and bundled std. The four-build static
  identity checks and `/bin/git` alias remain. Dedicated prepared-root rows cover disabled hook samples,
  dates without a zone database, submodule gitlinks, symlink pulls and missing service helpers, with complete
  byte snapshots and independent object checks. The leading-directory obstruction case in den#185 now
  requires an ordinary pre-write refusal, without a known-failure allowance. The merge-safety defect
  predates this repin and is also reproduced with the previous Den pin.
  The pin scope is no row worse than before, with merge refusal now correct: each context retains
  64 PASS, exactly 16 unchanged missing-helper FAILs (den#190) and four identity PASS records. The
  independent CI adapter preserves raw exit 1 and refuses any changed helper envelope or legacy failure.
  Test-only witness programs are not added to distribution roots.

- **Lock ranks and a ledger per lock word, in the test kernel only.** A kernel built with `tools/build-kernel
  --test-words` now counts, for each of `kernel/sync`'s eight lock words and each processor, the acquisitions, the
  releases, the spin before each take and the hold after it. Under the new test word `pax.smpdebug` it also checks
  that each processor takes the words in rank order: the kernel lock first, then the network's in the order
  `kernel/sync` documents, then console, then the heap. A word taken out of order, the kernel lock taken while
  holding a word, or the kernel lock given back while holding one, is named at that processor's next take of the
  kernel lock (`testwords: LOCK-RANK cpu C took WORD (rank R) holding WORD (rank S)`), and the kernel panics.
  `/proc/pax-klock` gains a `lock-ranks checked|off` line and one line per word and processor that took it.
  `pax.rankflip` takes two words out of order once, for the check's own proof. tests/mpx6-smp boots every test-built
  kind with `pax.smpdebug` and requires no rank violation (LOCK-RANK-CLEAN). It adds a `rank` kind that must catch
  the flip (LOCK-RANK), holds every word given back as often as taken (KLOCK-LEDGER (d)), and prints each word's spin
  (LOCK-WAIT). The hooks are in the test build's patch, in `kernel/sync` beside the ledger's, and the counting is in
  a test-build module, `tests/mpx6-smp.d/lockled.lu`. The shipped kernel is unchanged; TESTWORDS-LEDGER-ELF and
  KERNEL-NO-LEDGER hold it so. The prediction is in `notes/smp-lock-ranks.md`.

- **A ledger of the kernel lock, in the test kernel only.** A kernel built with `tools/build-kernel --test-words`
  now counts, for every take of the kernel lock, how long the taking processor spun for it and how long the hold
  lasted, keyed by the entry that took it (each system call by number, page faults, each interrupt vector), and
  prints the counters in `/proc/pax-klock`; `pax.klockhold=MS` makes the boot processor's tick hold the lock a known
  time once a second, for the ledger's own check. The test build applies the ledger's hooks
  (`tests/mpx6-smp.d/ledger.patch`) to its own copy of `kernel/`; the shipped kernel is built from `kernel/` as it
  is, which names no ledger, and has no `/proc/pax-klock`. tests/mpx6-smp's ledger kind holds the ledger to its
  closure, its exclusion and the known hold (KLOCK-LEDGER) and prints each processor's spin and each entry's holds
  with its longest since the boot (KLOCK-WAIT, KLOCK-HOLDS), also for SMP-BUILD's batches on the test kernel
  (`SMP_BUILD_KERNEL=test`). LEDGER-PATCH and KERNEL-NO-LEDGER keep the hooks in the patch and out of `kernel/`;
  TESTWORDS-LEDGER-ELF keeps the ledger out of the shipped ELF, and with `SMP_SHIPPED_AGAINST=ELF` holds the shipped
  kernel to another ELF where the machine loads it. SMP-BUILD-COST prints two shipped kernels' batch times
  (`SMP_BUILD_AGAINST`). A processor's longest hold leaves out kmain's first, which is the whole boot up to the first
  release. At one processor the ledger has no per-processor lines, so no spin is printed there. The prediction it was
  built to test is in `notes/smp-klock-ledger.md`, with why the hooks left the shipped kernel. A build that kept them
  there as empty calls measured 2.3% slower at four jobs in one take, but the same take on byte-identical kernels
  later read VOID, so no cost is shown. The hooks stay in the test build, where a byte comparison proves the shipped
  kernel is trunk's.

- **Every processor runs threads, under one kernel lock (SMP stage 2).** Each application processor now takes
  threads of programs from the one run queue, as the boot processor does; kernel threads stay on the boot processor.
  Every kernel entry but the NMI's takes one lock, owned by a processor and given back on every way into ring 3 or
  the idle loop, so the kernel runs on one processor at a time while programs run on all of them. A change to a
  page table another processor may be using is shot down there (vector 49) before the change returns; a signal to
  a thread running elsewhere reaches it by an interrupt (vector 48); a thread whose group another processor ended
  never runs again, and its slot and address space are freed only once no processor still uses them. After an
  execve from a thread that was not the leader, the new program's process is not reaped while a thread the exec
  ended still runs on another processor, whose last time slice is charged to that process, and a parent waiting
  for it is woken as each such thread leaves its processor (SMP-EXEC-LEAVE holds this whichever processor the host
  runs late); a switch that would charge a thread's time to a slot now holding another process panics by name. A
  page fault
  that arrives after another processor made its page present runs the instruction again. A stop reaches a thread
  of the stopped process running on another processor by vector 48, and the thread parks before it returns to
  ring 3; a write(2) already under way when the stop comes completes first, as on Linux, so a pipe drained at once
  may hold one more write and a pipe drained 50 ms on holds none (SMP-STOPWRITE, which first waits up to 2 s to
  see the writer on another processor and says how many looks that took). The end, and a panic,
  stop every other processor (interrupts off, halted) before the end's last writes or the panic's last line;
  `poweroff: not done`, `pax.panictest` and `pax.slowleave` (a processor held before it switches off a thread
  another ended, SMP-EXEC-LEAVE) exist only in a test build. `/proc/pax-cpus` says `active` as the
  processors that run threads, with each one's ticks in ring 3, interrupts taken, kernel threads run and
  shootdowns answered; it also says `heap-started 0|1`, whether the kernel's heap was started (the console kernel
  starts none, and an allocation there panics by name), and the signal counts, `signals set S merged M taken T
  slept-with-one-pending P` (raises that set a pending bit, raises merged into a signal already pending, signals
  taken, and sleeps entered with a signal the sleeper would take already pending).
  `/sys/devices/system/cpu/online`, `sched_getaffinity` and `Cpus_allowed` say the same set as `active`.
  `pax.cpus=N` on the command line lets N processors run threads (`pax.cpus=1` is the previous behaviour, the
  others started and idle) and `nosmp` still leaves them in the bootloader. With one processor no boot changes.
  `tests/mpx6-smp` holds the rows, at 2, 4 and 16 processors. `tests/mpx5-jobs`' probe (`user/elf/jobs.c`)
  collects a stop's SIGCHLDs before it reaps the stop, on both sides: Linux, when the reap comes first, can
  report the stopped child's signal as 0 (pax#541). It also watches a stopped member of an orphaned group from
  50 ms after the stop, once a write in progress has completed.

- **The carried editor includes syntax highlighting.** yew moves from `3a9983ee` to `cec65826`, with its
  embedded syntax definitions and themes, still built by its own wolf 0.2.36 manifest. No shared compiler pin
  changes. `tests/mpx5-yew` checks a `.lu` keyword's effective SGR at the console through PS/2 and USB, on Linux
  and over ssh, with controlled truecolor rows kept separate from the printed default `TERM=linux`
  foreground observation. The arrow-byte checks are baseline guards: Ctrl+Alt+Up/Down still add cursors in
  **H mode only**; this repin changes no bindings or console palette.

- **Your own shell file at login.** `/etc/shrc` ends by running `~/.config/pelt/shrc` when it is a readable
  regular file: at a console login, in a terminal over ssh and in a shell from `su USER`, as the account whose
  `HOME` it is; not for a command over ssh or `sudo -s`, which read no `ENV`. PAX ships no such file. The dev
  image's two exports now come before it, so the account's file runs last on every image. Where pid 1 is the
  shell (the dev and release images), an `exit` in the file halts the machine, as `exit` typed there does.
  `tests/mpx5-init` I17-I21 (its line runs; no file, an unreadable file or a directory change nothing; a failing
  file leaves the login usable; `exec` replaces the login shell; Ctrl-C reaches a file that waits) and
  `tests/mpx5-burrowd` B44 and B45 hold it; `--rows hook` runs those alone.

- **warren's console rows against the shipped dev image.** `tests/distribution-warren IMAGE_DIRECTORY` takes
  `tools/mkdistribution`'s output and runs warren's own `tests/pax/console_rows.py` from the commit the image names.
  By default it asks every row that file asks, on BIOS with a USB keyboard and on UEFI with a PS/2 one, and each of
  warren's rows becomes one of the suite's rows. Before any boot, the suite runs its judge's self-test. It then checks
  that the ISO boots the archive it reads, and that the archive's warren is the build its release file and digests
  name, a static x86-64 executable. Those bytes, run on the host, must name the version of warren's tree at that
  commit. A row that printed nothing fails. The suite builds and pins nothing of its own.

- **alpha on the image, with nothing to start.** `/bin/alpha`, the service
  manager in wolf (`user/alpha.pin`), is in both images: `tools/mkalpha`
  builds it from alpha's own tree with the toolchain that tree pins, through
  its own `tools/build --static`, in two checkouts that must agree byte for
  byte, and ships the stripped copy, which `tools/distribution-root` holds to
  the builder's sums. No unit ships and nothing runs it at boot: the boot
  hooks and `/etc/pax-run` are unchanged, so it is a program to type.
  `tests/mpx6-services` boots it under QEMU and types at it (A0): `alpha
  --version` prints the version line the same binary prints on Linux,
  `alpha check --root /` counts no unit, and `alpha status` finds no manager
  (status 3). `--latest` images take alpha's trunk head.

- **fsck.ext2 at any size ext2 and ext3 name.** The offline checker no longer refuses volumes past 4,194,304
  blocks, 1,048,576 inodes or 512 groups: ownership is one bit a block and an inode's state three bytes, inode tables
  and bitmaps are read a group at a time, and only directories keep their block lists. A 1 TB root of 244 million
  blocks and 61 million inodes is checked in about 214 MiB and a minute; 16 TiB with few inodes in 561 MiB. Journals
  of up to 1 GiB are read. A volume of more than 2^30 inodes or 2^20 groups is refused by name.
  `tests/mpx6-fsck.d/capacity.py` checks five sizes from 8 GiB to 16 TiB less a block on hosted runs and the owner-sized roots locally, each
  against e2fsck's verdict, with both checkers' peak memory stated.

- **One way into the file systems.** kernel/tree, kernel/fstab, kernel/files and kernel/procfs reach a mounted
  volume only through the new `kernel/volume`, which forwards each of the 65 items they use to kernel/ext2 or
  kernel/journal unchanged; a second on-disk format will sit beside ext2 there. No behaviour changes.
  `tests/mpx6-ext2`'s SEAM-CALLERS row (`--only seam` runs it alone) names any kernel source that reaches ext2
  or the journal another way.

- **Every processor is started and parked idle, each with its own state (SMP stage 1).** PAX asks the bootloader
  for every processor (Limine's MP feature) and releases each application processor into the kernel: its own
  record (GS's base in ring 0), GDT, TSS and five guarded 16 KiB stacks (its idle stack and one each for the double
  fault, the NMI, the machine check and #DB), CR0, CR4, EFER, XCR0 and the SYSCALL MSRs as the boot processor has
  them, and its local APIC timer at 100 Hz from the boot processor's calibration. It then halts between its ticks.
  The boot processor still runs every thread, system call and device interrupt; the scheduler's tick and switch stop
  any other processor that reaches them, and the boot processor names it. A system call and every change of ring
  now swaps GS (SWAPGS), so ring 0 always finds its processor's record and ring 3 never sees it; the running
  thread's slot and the system call's stack words live in that record. `/proc/pax-cpus` adds `started`, `idle` and
  a line per processor (its APIC ID, state, current thread, ticks, idle wake-ups and NMIs); `active` stays 1. With
  one processor no boot line changes; with more, one line says how many are idle and a second that no record, GDT,
  TSS or stack is shared. An application processor costs 84 KiB. The kernel's first step takes the processors out of
  the bootloader's parked loop, which spins (left there, 16 processors on 8 host threads slowed a boot from 480 to
  820 ms), and halts them until the boot processor's control state is final. `nosmp` on the command line runs none
  and sends each INIT, so it waits for a startup IPI as it did before the bootloader started it, and the boot is the
  one-processor boot it was. `tests/mpx6-cpus` holds
  the rows, QEMU's register dump of every processor beside the kernel's own lines, at 1, 2, 4 and 16 processors.

- **A logout at the console: pid 1 stays (px124, px156, pax#352).** An installed
  PAX's pid 1 is now `/bin/init` (`user/init`, in wolf): `/etc/pax-run` still
  names `/bin/login`, which, run as pid 1, execs it. init mounts a fresh tmpfs
  on `/run`, makes `/run/user/UID` (0700, the account's) for every account
  with a login shell, runs what login ran as pid 1 (sudo's records emptied,
  `pax-boot-status record`, the boot hooks), gives the console up, and then
  starts `/bin/login` on it in a session of its own, again after each session
  ends. So `exit`, `logout` (a function of `/etc/shrc`) and Ctrl-D at an
  empty prompt give `HOST login:` again instead of halting the machine. What
  the session left is hung up: SIGHUP and SIGCONT to each process still in
  it, SIGKILL 2 s later to one still there (one line on the console); a
  process that called setsid goes on and is reaped by init when it ends; the
  hooks' services (burrowd) and ssh sessions are untouched; the console's
  modes are put back and it is root's 0600 between sessions. login sets
  `XDG_RUNTIME_DIR`. init reaps whatever the kernel hands it as soon as it
  ends, so a program whose parent ended first no longer stays a zombie under
  pid 1 (the shell, until now, never waited for it). The boot's duties run
  once a boot: `exec /bin/login` logs in again without running the hooks,
  `pax-boot-status record` or the boot's login record a second time, or
  emptying sudo's records. The boot's record in utmp and wtmp is init's, and
  a console logout is its own record (DEAD_PROCESS, as utmp(5) has init write
  it), so `last` ends the session at the logout. The dev and release images
  and the live stick keep their root-shell pid 1. `tests/mpx5-init` holds the
  console's rows (I14 the orphan, I15 the second start, I16 the logout's
  record), `tests/mpx5-burrowd` B30-B32 the ssh side, and `tests/mpx6-logs`
  the records with init as pid 1: `notes/px124-pid-1.md`.

- **What PAX can do for a terminal multiplexer, measured (px125).** A new suite,
  `tests/mpx7-mux`, asks PAX every question a multiplexer's server and client
  ask of their system, row by row against Ubuntu 24.04 running the same
  static programs: 32 ptys in one epoll loop, a 50 MB flood with every byte
  in order and the other panes answering within a tick, back-pressure,
  SIGWINCH through a pty inside a pty, the signal keys, a daemon that
  outlives its starter, Unix sockets (mode, owner, 16 clients, peer
  credentials, a stale file), non-blocking I/O and the loop's timers, termios
  raw and back, the same work through wolf-std alone, and on the console what
  a client draws, asks and types (Ctrl-Space as NUL and the box-drawing,
  arrow and powerline glyphs, which pax#461 fixed). The gaps are issues: a
  Unix stream's 64 KiB before EAGAIN, the loop calls PAX lacks
  (sendmsg/recvmsg, timerfd, signalfd, ppoll), the console's subset, and two
  wolf-std calls: `notes/px125-multiplexer-readiness.md`.

- **The kernel's log kept across reboots, and who logged in (px133).** `logd`, started at boot, appends every
  record of `/dev/kmsg` to `/var/log/kern.log` (root's): wall time, time since boot, level, sequence number and
  text, a line naming each boot and saying when the previous one ended without its end line, records the
  ring dropped counted, never more than a second's lines lost to a power cut, rotated at 1 MiB with four
  kept. The login records are utmp(5)'s: `login`, burrowd and pid 1 write `/var/run/utmp`, `/var/log/wtmp`
  and `/var/log/btmp`, and the new `last` and `lastb` read them as util-linux's do (`last -e` adds how each
  session ended; boreutils' `who` reads utmp on Linux alone for now). logd also holds every other file of `/var/log` to a cap. Held by
  `tests/mpx6-logs` over eight boots of one log volume, power cuts among them.

- **A program can prove a journal is live: `/proc/fs/jbd2` and `/sys/dev/block`.** While a volume's journal is
  live (mounted read-write, writing through it, not failed), `/proc/fs/jbd2/<device>-<journal inode>` is there
  (`vda2-8`), with PAX's own `info` lines; it goes when the journal aborts and at the unmount, and plain ext2 and a
  read-only mount never have one. `/sys/dev/block/<major>:<minor>` links each disk and partition to
  `../../class/block/<name>`, so stat's `st_dev` names its device. That is the Linux path of paxage's journal
  check; pxg's behaviour does not change until paxage takes it up on PAX. `tests/mpx6-journal` J11's JP rows run
  that check in the guest; the Linux side, measured black-box, is `notes/px162/linux-jbd2.txt`.

- **The installer formats a journalled root: ext3 by default, ext2 a named choice.** `pax-install` now writes
  an ext3 root with a 16 MiB journal (`data=ordered`), which PAX replays after a power cut, in the guided flow,
  `--dry-run` and `--install`; `--ext2-preview` still installs the ext2 developer preview without a journal.
  `paxext2 --journal BLOCKS` writes the journal (an empty internal one in inode 8, held to `mke2fs -t ext3` by
  `e2fsck -fn` and `dumpe2fs`). Each profile's plan has its own confirmation token: an ext2 plan and its token are
  byte for byte the earlier installers', and an ext3 token ends in ` ext3`, so neither confirms the other. An
  ext3 root under 64 MiB is refused by name before any write. The written root is held to the plan (a journal
  in inode 8 for ext3, none for ext2), the installed `limine.conf` and `/etc/fstab` name ext3, and an upgrade
  regenerates the root's own profile's texts: an ext2 install keeps ext2 and its texts byte for byte, and is
  never converted. The image's own install takes the default. `tests/mpx6-install` installs both profiles,
  checks the ext3 root with Linux's `e2fsck -fn`, cuts its power mid-write, and checks it clean again after
  PAX's replay (`powercut.py`).

- **A journal whose replay start lies outside its log is refused, the log kept (pax#419).** The journal's
  superblock names where its log begins (`s_start`); a value that is not 0 and not one of the log's own blocks,
  from `s_first` up to `s_maxlen`, made the replay read a block no transaction wrote, find nothing, and empty the
  log as if it held nothing, so a volume with damaged journal geometry lost its recovery log at the first mount.
  The mount now refuses it by name before any write, read-write or read-only (`the journal's s_start is outside
  its log`), and the log stays for an offline check. PAX's own `fsck.ext2` already refused it.
  `tests/mpx6-journal` J11's JF-start rows: past the log, past the journal inode, before the log, and a start at
  the log's last block as the control.

- **An inode's change is no longer lost under write-back, and a lost change is said as a kernel bug, never as the disk's error (px164).**
  An installed root on plain ext2, mounted write-back, said `ext2: sda2: an I/O error writing block 328169` while the
  machine sat at its shell prompt, with no error from the disk. Block 328169 is an inode table's. Every change to an
  inode wrote the inode's bytes into the buffer `inode()` returned and then called `idirty`, which found the block
  again through the group's descriptor: a `get` between the change and its mark, against the cache's rule. When the
  descriptor block was not cached, the clock hand ran, and under write-back it passes dirty metadata by (px151's
  order), so on a volume where many inodes had changed since the flusher's last turn it chose among few buffers, the
  inode's clean one among them. The change was gone, and the mark found no block. The window was there since px63;
  px151's skip made it reachable.
  - **The fix.** An inode's writers keep the block `inode_w` read and mark it (`imark`) with nothing asked for in
    between.
  - **Said by name.** Every mark names the address its change went through, and kernel/block's `written` says
    whether that is still the block's buffer. A change lost before its mark is `ext2: vda: a kernel bug: ext2
    dirtied an uncached block N; the change is lost (not a disk error)`, or, through a stale buffer now another
    block's, a line naming that block (forgotten when clean, so the stray bytes never reach the disk). The first
    eight a volume are said and all are counted; the volume is not marked clean at its unmount.
  - **Rows.** `tests/mpx6-ext2-cache`: a write-back volume of 12,000 files in 120 directories (20 GiB, sparse),
    `chmod` of every file (modes), a walk that moves every access time beside an appender, then the flusher's idle
    turns (scene), and the same under memory pressure (pressure); every inode is then read from the disk by
    e2fsprogs. Before: modes lost 793 and 801 of 12,000 changes in two takes, with the installed root's very line.
    After: every mode, every access time and every appended line is on the disk, and `e2fsck -fn` is clean.

- **A power cut no longer leaves a name of an inode that is not there, and an upgrade cut that way resumes (px151, pax#442).**
  An upgrade cut by power while it wrote `/bin/burrowd.pax-tmp` left the temporary's directory entry and its
  inode's bitmap bit on the disk, but not the inode: under write-back the buffer cache's clock hand had written the
  directory block and the bitmap, which no later change touched, and kept the inode's table block, which every write
  touched. On the next boot the lookup found the name, read the zero inode as no file, and the create added a second
  entry with the same name; the step then stopped at `io`, and the root needed `e2fsck`. Three changes:
  - **Damage is refused by name.** A lookup that finds a directory entry naming an inode that is zero, unused or
    without links answers EIO, never ENOENT, and says so once; ext2 never adds a second entry for a name its
    directory holds, dangling or not (EEXIST, checked before anything is allocated). The installer's `tmp_of` tells damage from absence: on
    EIO it stops with what to do (power off, boot other media, `e2fsck -f` the unmounted root, retry).
  - **Writes reach the disk in order.** A plain ext2 volume marks each metadata block with an order class (the
    bitmaps, group descriptors and superblock; the indirect blocks by level and a symbolic link's block; the inode
    tables; the directory blocks), and kernel/block writes them class by class, FLUSHing between. Under write-back
    the clock hand no longer takes dirty metadata: it reaches the disk at a sync (the flusher's every five seconds)
    or at an ordered write, so an inode, its bit and every block it points at are on the disk before any name of it.
    The other direction is kept too: a name's removal is written in order at once, before the inode loses a link;
    a freed block or inode keeps its bit until an ordered write has put the pointers to it, and its name, off the
    disk; a directory block just made is written before the pointer to it. A cut leaves leaks at most. A sync of a
    write-back volume FLUSHes once a class instead of once (11 FLUSHes instead of 5 in the cut row's resumed boot).
    Write-through mounts and journalled volumes are unchanged.
  - **Rows.** `tests/mpx6-ext2` E10: two images damaged by debugfs (a zero inode, as the cut left; an unused one):
    lookup EIO, no duplicate made by four creates, `tmp_of`'s exact instruction. E11: the installer's real `put_file`
    replacing `/bin/burrowd`, cut by a hardware breakpoint inside `ext2.wspan` at 6 MiB of the temporary, then booted
    again to resume the same `put_file`. Before: the cut root failed `e2fsck -fn` with `i_size is 2031616, should be
    4243456`, `i_blocks is 4048, should be 8296` and `Block bitmap differences: +(1035--2071)`. After: clean at the
    cut and after the resume, on BIOS and UEFI, the unclean state kept; a valid leftover temporary is removed and the
    replace finishes clean.
  Not covered (ext2 has no journal): a cut in the middle of a sync can still leave a file's block count or size
  behind its blocks, and a rename across directories two names or none for a moment; `e2fsck -fy` mends both.
- **The end waits out a daemon's last writes on a slow disk (pax#472).** At a reboot, a halt or a power-off every
  program left has a grace of 2 s after SIGTERM. PAX waits for a disk with interrupts off, and since the tick count
  follows the clock a slow write or fsync(2) spent the grace while nothing could run: a daemon whose SIGTERM work
  synced a file was sent SIGKILL before its next write, and logd's shutdown record could be lost from
  /var/log/wtmp. The grace now counts the ticks the timer delivers (a stretch with interrupts off delivers one),
  bounded at 30 s by the clock, and a new line names every program SIGKILL ends:
  `PAX: SIGKILL at the end: sh pid 16 (the 2000 ms grace ran in 2000 ms)`. tests/mpx6-root's R12 boots a daemon
  that syncs five writes at SIGTERM on a disk QEMU holds to two writes a second and finds its last line on the disk;
  R13 holds the 30 s bound and its line; R9 requires the new line.

- **A pipe's, a socket's and a pty's reader runs at once beside a busy process; socket buffers hold 64 KiB
  (px159).** A change to any pipe, socket or pty woke every thread waiting on any of them, at the tail of the run
  queue, so a reader waited out the quantum of whatever process was computing: beside one CPU-bound process a byte's
  round trip between two processes over a pipe, a socketpair or a pty took about 10 ms (p99 10.7 to 11.1 ms, against
  137 to 149 us with no such process), and a terminal multiplexer, its editor and the editor's language server paid
  that on every hop of every key. Now it takes what it takes with none: p99 27 to 41 us beside the hog, 40 to 41 us
  without (KVM, one boot each, native tier).
  Now a call that waits names what it looked at, and a change to a pipe's or socket's buffer, a pty or an eventfd
  wakes only those threads, at the head of the queue, under the bound that already lets a thread that is not urgent
  run after a quantum's wait. An urgent thread keeps other urgent ones off the processor for its first millisecond
  only, so a reader that goes on to compute no longer holds off a key's reader for its quantum. A change of any other
  kind (an end opened or closed, a connection, the network, the log) still wakes every waiter. An AF_UNIX socket's
  buffer holds 64 KiB each way instead of 4 KiB, as a pipe's does: a 19 KiB frame crosses in one write and one read
  instead of five round trips. Its frames are taken as bytes are written, up to 128 KiB a connection while it is
  open, and none for an idle one (8 KiB before, from the start); with no frame free, a stream write is short and a
  message is refused whole (-ENOBUFS). A
  SOCK_SEQPACKET socketpair takes a message of up to 65,528 bytes whole, as Linux takes an 8,000-byte one (it was
  -EMSGSIZE past 4,088).
  `tests/mpx6-latency` holds both: L9, the round trip's p99 over each of the three beside a CPU-bound process within
  three times the same with none (or that plus 2 ms), under KVM; L10, a 19,456-byte write without waiting on a
  socketpair and on a path connection taken whole and read whole in one read, on every tier.

- **Process slots: 64 to 1,024 (px126).** PAX held 64 threads system-wide,
  about 28 wolf programs; it now holds 1,024. A slot costs memory only while it
  lives: a thread its kernel stack and FPU area, a process its 48 KiB area,
  mapped from frames instead of kept in `.bss` for every slot, so the table
  takes 1.9 MiB where 64 slots took 3.1 MiB and a 256 MiB machine starts with
  1.2 MiB more free. Every walk of the slots stops at the highest one in use,
  the tick and the switch walk only when a deadline has come, and a pid finds
  its slot by a hint, so a yield among 16 or 64 processes costs less than
  before and among 1,000 about twice that. When the table is full, `fork`,
  `clone` and `clone3` still answer EAGAIN, and the log says `no free process
  slot` once a run instead of once a call. A user other than root holds at
  most 512 threads (RLIMIT_NPROC, which `prlimit64` and `/proc/<pid>/limits`
  now report), so no user takes the slots root needs. The wake-everyone rule
  for pipes is measured, not changed. `tests/mpx5-slots` holds the rows:
  `notes/px126-process-slots.md`.

- **A spare USB pointer interface no longer writes over the quiet login prompt (pax#402).** Its
  refusal keeps the same wording in `sudo dmesg` at informational level while another pointer is
  driven. If none is working, including after the last one is unplugged, the refusal remains visible
  at error level; enumeration failures are errors too. USB selection and enumeration are unchanged.
  `tests/mpx6-usb --topology refusal` checks the framebuffer and the log with a nested composite HID
  fixture, real login and sudo; the fixture does not identify the physical device’s descriptors.

- **The kernel's log kept and read back; a quiet console's screen spared a program's ordinary end (px130,
  pax#383).** Every kernel line goes into a ring of 128 KiB with a level and its time since boot, as well as
  to the serial port as before. `dmesg` (new on every image) prints it for root; `/dev/kmsg` and `syslog(2)`
  read it as on Linux, held row for row to a real Linux's answers by `tests/mpx5-kmsg`, and
  `/proc/sys/kernel/dmesg_restrict` (1) keeps it root's. Under `quiet` (every shipped image and installed
  system), once the first program starts, lines below a warning stay off the screen: a pipeline's SIGPIPE, a
  Ctrl-C or a session's hangup over ssh no longer draws over the console's prompt. `sudo dmesg -n 8` or
  `loglevel=8` draws everything again. `tests/mpx5-burrowd` B40-B43 hold the installed shape:
  `notes/px130-the-system-log.md`, which also measures which programs die by which signals in ordinary work
  over ssh and proposes a log service for user space.

- **Random bytes a program can trust, or a refusal by name (dw02).** getrandom with flags 0, `GRND_RANDOM` or
  `GRND_NONBLOCK`, and reads of `/dev/random` and `/dev/urandom`, now answer RDRAND words, each draw's carry flag
  checked and a zero, all ones or a repeated word refused, or fail: `EAGAIN` when the processor has no RDRAND, `EIO`
  when RDRAND failed. Before, a machine without RDRAND got a fold of the time-stamp counter from every one of them,
  silently, and a stuck RDRAND that reported all ones was taken as random. `GRND_INSECURE`, `AT_RANDOM` and the
  kernel's own words keep the old answer. `/proc/pax-random` says whether the strict calls are served (`ready yes` or
  `ready no`, and why), and the command line's `pax.rdrand_fail=N` and `pax.rdrand_stuck` make RDRAND fail for tests.
  On a machine without RDRAND, ssh, TLS, setting a password, the installer, yew and a few utilities stop by name or
  by wolf's trap: `notes/dw02-the-entropy-contract.md` lists them. `tests/mpx6-entropy` holds it.

- **A device's wake-ups no longer hold everything else off: urgency gives way after a quantum's wait (px131e).**
  px131 put the threads a device's work wakes at the head of the run queue, marked urgent, and the tick did not
  switch away from an urgent thread. Under a stream of frames that never paused, the network thread and the readers
  it woke were urgent again before anything else ran, so a thread that was not urgent waited until the stream
  stopped. lobo's master, woken by its control client over a unix socket, answered a reload under load in up to
  7.6 s instead of 0.3 s, and on a slower CI runner in 20 s or not within a minute (the client gives it 2 s). A 1 ms
  sleeper beside a saturating ping flood woke up to 0.8 s late. Now, once a thread that is not urgent has waited in
  the queue for a whole quantum (two ticks) with none of its kind run, an urgent wake joins the queue's tail without
  its mark, and neither the tick nor a device's interrupt switches to an urgent head until one of those threads has
  run. `tests/mpx6-latency` holds it with two rows under KVM, each bounded at 100 ms. L7 is the sleeper's worst wake
  beside the saturating flood: 0.48 to 0.80 s before, 39 to 56 ms after on the native tier, 19 ms on release. L8 is
  the worst round trip of a byte over a unix socket beside the same flood, lobo's control in small: 0.37 to 0.77 s
  before, 16 to 20 ms after on the native tier, under 1 ms on release. L5 and L6 hold as before. At saturation the
  native tier now answers fewer frames, 11,000 to 15,000 a second instead of 43,000 to 63,000, because the other
  threads get their turns: a hog beside the flood keeps 0.89 to 0.94 of its share instead of 0.29 to 0.67. The
  release tier answers 125,000 to 134,000 a second before and after.

- **`cat FILE` prints on a terminal again: sendfile and splice write to a pty (px141, pax#422).** A
  pty's master and slave were outputs `write` served and `sendfile` and `splice` did not: their copy
  loop counted the bytes, moved the input's offset and wrote nothing. boreutils' `cat` copies with
  `copy_file_range`, then `sendfile`, then `splice`, so `cat FILE`, `cat < FILE` and `cat FILE | cat`
  printed nothing and exited 0 when the output was a pseudo-terminal, an ssh session's among them
  (`cat -n` and `head`, which read and write, printed). Both calls now write to either end of a pty by
  its own write's rules: a slave's NL as CR NL under ONLCR, what its queue takes and a short count once
  it fills, a full one waiting or -EAGAIN by the descriptor's O_NONBLOCK, the background rule under
  TOSTOP. Every other output now has a branch of its own in both calls, and the ones they do not write
  (an eventfd, an epoll descriptor, a file of /proc or /sys, /dev/dsp, /dev/full, a slave whose master
  has closed) answer -EINVAL with nothing moved, as Linux 7.2.4 answered each; /dev/full's `sendfile`
  answered -ENOSPC, and the others fell into the same counting loop. `tests/mpx5-pty` boots a third
  image, `ptyprobe copy`: the calls onto both ends, `cat` in its three shapes onto a slave read back
  from the master byte for byte (a 150,000-byte file, larger than the pty's buffer, among them) and the
  refused outputs, held to Linux's transcript as root and as a user; `tests/mpx3-sound`'s dspprobe asks
  the two calls of /dev/dsp.

- **The clocks keep real time through long calls, and the network's and the keyboard's wake-ups run at once
  (px131).** A tick due while interrupts were off waited, and every further one in the same stretch was lost,
  so CLOCK_MONOTONIC, CLOCK_REALTIME and every sleep and timeout ran slow beside a long call (6 to 9 % of real
  time kept beside the worst loads). The tick count now follows the kernel's clock (the HPET, else the ACPI PM
  timer): a stretch with interrupts off makes a deadline late by at most the stretch, never
  wrong, and both clocks keep the clock's time. And a device's work no longer waits behind a busy process: the
  network thread, the readers it wakes and the console's readers go to the head of the queue and run at once,
  so a host's ping beside a CPU-bound process costs about what it costs at idle (0.7 ms in the median, 27 ms
  before: a quantum a hop). `tests/mpx6-latency` holds both (its clock, wake-up and flood rows), and a hog still keeps
  its share under a ping flood (82 to 85 % of it). USB's command and transfer waits look at their completion
  before their deadline. Closes pax#384 (the wall clock stood still during a console flood).
  `notes/px131-clocks-and-wake-ups.md`.

- **What the kernel holds too long, measured; three long calls made short (px131).** Every system call
  runs with interrupts off until it returns, so the longest call a program can make is how long the tick,
  the network and every other process wait. `latency` on the kernel's command line turns on an instrument
  (`/proc/pax-latency`: the longest stretch with interrupts off and the call that made it, the scheduler's
  longest gap, the ticks lost), and `tests/mpx6-latency` measures a sleeper, a loopback echo and a host's
  pings beside each load, against Linux in a virtual machine of the same shape. Three calls a user could
  make long are short now: munmap of a range with nothing mapped (3 s for 1 TiB, now under 0.3 ms), getrandom
  (1.5 s for 8 MiB; it fills a page at a time and gives at most 16 KiB a call, as getrandom(2) allows) and
  reads of /proc/<pid>/mem (0.4 s for 8 MiB, now 1.6 ms). The console's write, a large file write and fork
  of a large process still hold interrupts off for their length: `notes/px131-long-kernel-paths.md` ranks
  every long path and proposes the general rule.

- **The console draws only what changes, once a write (px129).** At a real
  machine's console, full-screen programs drew visibly slowly while the same
  programs over ssh did not: the screen drew every cell a program wrote, at once
  and byte by byte, whether or not its pixels changed, so a clear and a repaint
  drew the screen twice, a scrolled line drew every cell of a screen of text,
  and with the cursor shown every character drew two cells. The screen now keeps
  a second grid of what the framebuffer shows: a write updates the cell grid,
  and its end draws each cell that differs, a run of neighbouring cells a pixel
  row at a time with no division a pixel. Under KVM at 2560×1440 (QEMU's
  framebuffer is host memory, so this is the CPU's share alone) a full screen
  went from 10.6 to 4.2 ms, ten scrolled lines from 101 to 4.1 ms, a clear and a
  repaint from 20 to 4.5 ms, yew's F mode opening from 7.8 to 2.3 ms and a step
  of cub from 11.2 to 5.2 ms; the pictures are pixel for pixel what they were.
  The grid is now up to 320 columns, so a 2560-pixel display shows a whole grid
  (pax#357). `user/elf/conspeed.c` measures any terminal in one command, and
  `tests/mpx3-conspeed` holds the figures to rows at 2560×1440, its table read
  off the screen of a machine with no COM1. Under KVM a row holds a test's
  drawing (its bytes' parse taken off) against a CPU loop of the same boot, so
  it holds on a desktop and a laptop alike; CI's runners boot under TCG, where
  those rows are skipped by name, so local records hold them. mpx5-pty's
  session driver now waits for pelt's prompt before it resizes the pty
  (pax#382): it resized the moment a command's marker came, and whether pelt
  redrew its prompt turned on timing, which the cheaper console writes moved.

- **A console write never waits on the serial port (px129).** On a machine
  with a UART at COM1, every byte written to the console waited for the UART to
  send the one before it, 86.8 µs at 115200 baud with interrupts off, so a
  screen of text took 2 s to write and the rest of the machine waited with it.
  The kernel now sends COM1's bytes through a 64 KiB ring that the UART's
  transmit interrupt drains, 16 bytes at a time into its FIFO; a writer only
  stores a byte, and a full ring drops bytes and counts them
  (`/proc/pax-boot`'s `serial` line). Halt, reboot and power-off send what the
  ring holds first. `pax.serial=log` on the kernel command line keeps programs'
  terminal output off COM1, leaving the kernel's own lines; programs' output
  is still mirrored by default. Under QEMU, whose UART sends as fast as it is
  written, COM1's bytes are unchanged. `tests/mpx3-conspeed` boots a second
  time with COM1 drained at 115200 baud and holds a console write's time (C9),
  the backlog's drain while programs sleep (C10) and a write into a full ring
  (C11: a dropped byte touches the UART once in 256). `conspeed` 5 bounds its
  run by bytes as well as time, so no single frame can outrun it:
  `notes/px129-console-speed.md` §11.

- **ligature, the linker in wolf, on the dev image beside lld (px128).** The dev image carries
  `/usr/bin/ligature`, built static from ligature's pinned commit (`user/ligature.pin`, `tools/mkligature`)
  as clef and trash are, and `/etc/pax-release` names it. lld stays the default for `wolf build` on the
  machine. `export WOLF_LD=/usr/bin/ligature` selects ligature, which also silences wolf's note naming lld,
  and `WOLF_LD=cc` brings lld back for one build. On the 2 GiB guest the image is tested with, ligature
  `8594073c` links hello, a program using `std.net` and `std.process`, itself (compiled and linked on PAX),
  pelt and den, in 2.2 to 2.8 s at peaks of 174 to 234 MiB (lld: under 0.1 s, 123 to 143 MiB). If it fails,
  the build fails by name and nothing falls back to lld. `tests/distribution-ligature` holds both linkers to
  the same behaviour on the image and measures each link; `tests/distribution` holds the image to the pinned
  binary: `notes/px128-ligature-on-the-image.md`.

- **A shell over ssh at a terminal runs /etc/shrc (px123, pax#368).** burrowd
  gave its sessions no ENV, so the login shell of `ssh host` never ran
  /etc/shrc: no lope hook, no autocd (a bare `../` answered `permission
  denied`), no `g` or `gi`. burrowd_config's SetEnv line (tools/system-env)
  now ends with ENV=/etc/shrc, as the console's shell is started with; a
  command over ssh is not interactive and still reads no ENV.
  `tests/mpx5-burrowd` B28 holds the terminal session, B29 the command.

- **The images' pins at what the first --latest image carried, sniff, and
  --latest on trunk (px123).** The dev compiler moves to wolf 0.2.39, lupin to
  0.1.61, lupin's std to wolf-std 77cf3210, pelt to b80d6570, yew to 3a9983ee
  and den to 291011dd, so an image built from the pins carries what the
  first --latest image did. sniff, the debugger in wolf, ships as
  `/bin/sniff` (`tools/mksniff`, `user/sniff.pin`). `tools/mkdistribution
  --latest` (and its chunked `--latest-step` and `--latest-from`) builds the
  images from every tree's trunk head, lupin's newest release and the dev
  compiler's pin, an overlay only with a green record or as `ungated`, and
  `/etc/pax-release` names each sha and whether it is merged
  (`tools/latest-resolve`, `tests/latest`, census's C7).
  `tests/mpx6-install.d/ssh-upgrade.py` can send a built archive as it is to a
  disk as an earlier upgrade left it, and S5 holds the refusals over ssh.

- **mpx3-shell and mpx5-pelt fit their limits again (px122).** Trunk's
  all-tier runs after #344 were cut at these jobs' limits, `mpx3-shell` at
  120 minutes and `mpx5-pelt` at 210, in steps that were passing rows at
  their usual rate. Both jobs already ran within minutes of their limits on
  the slower hosted runners; #344 made the release kernel's build about a
  quarter slower, and that tipped `mpx3-shell` over. `mpx3-shell` had no
  budget row, and `mpx5-pelt`'s floor left out its USB typing step. Both
  are now held step by step to their measured floors with 40% headroom
  (`tests/ci-budgets.py`, `tests/ci-budgets.d/shell-pelt.json`), and a named
  step that no attempt has timed fails the plan job of its own pull request.
  The limits are tiered: `mpx3-shell` 190 minutes and `mpx5-pelt` 350 in the
  all tier and a partial dispatch, 120 and 210 in pr and full as before. The
  slower build came from `/proc/pax-boot`'s text growing in one function
  (kernel/procfs): it is now written through small functions, the text the
  same byte for byte, and `kmain_console`'s release build is faster than
  before #344. No suite's rows or legs changed: `notes/px122-the-cut-runs.md`.

- **A terminal over ssh (px123).** burrow moves to 7aa182f (burrow#24 and
  burrow#26): `ssh host` from a terminal gives the login shell on a
  pseudo-terminal of its own,
  with pelt's prompt and line editing, job control, the window size and its
  changes, and a bare `sudo` asking on that session; a command with no terminal
  runs in a session of its own with none. The boot hook now starts burrowd with
  SIGINT and SIGQUIT at their defaults: started from an asynchronous list in a
  shell without job control it had both ignored (POSIX XCU 2.11), and every
  program run over ssh inherited that, so Ctrl-C and Ctrl-\ reached nothing;
  burrow now starts a session's program with every signal at its default as
  well. `tests/mpx5-burrowd` B19-B27 hold the terminal and burrowd's own
  dispositions; B12, B15 and B9 say what sessions without one now do.

- **A program built on PAX finds a host by name (px127).** A wolf program
  `wolf build` makes on the dev image is linked against musl, whose resolver
  reads its DNS answers with `recvmsg`, which PAX answered -ENOSYS: the
  answers came and stayed unread, and `net.connect("github.com:443")` failed
  with `io` after five seconds while an address connected and den (glibc)
  resolved the same name. The kernel now serves `recvmsg` on an AF_INET
  datagram socket, held to Linux case by case (`tests/mpx4-console-push` N1),
  through musl's resolver (N3), and on the dev image itself
  (`tests/distribution-net` N2-N4, a program built on the box dialling through
  a DNS server behind the router and through `/etc/hosts`). On an image
  without it, a name listed in `/etc/hosts` resolves.

- **A USB device plugged in after boot gets a record (px120, pax#348).** On a
  machine with memory above 4 GiB, once the kernel had handed out more frames
  than lie below 4 GiB, every device plugged in after boot was refused with
  `xhci N: no device record memory`, again on every pass of the scan (about
  four a second under QEMU): the xHCI driver took the frame allocator's next frame and refused it
  when it lay above 4 GiB, and the allocator's next-fit hint stays above 4 GiB
  once it has passed it. kernel/frames now hands out the lowest free frame
  below a limit (`alloc_below`), which the driver asks for. A device that
  cannot be taken (no device slot left, say) is said once and not tried again
  until its port changes, so a refusal is one line a plug, never a stream; a
  slot the controller gives past the ones enabled is given back.
  `tests/mpx6-usb`'s new hotplug session plugs mice, a keyboard and two
  composite HID devices (a mouse with keyboard and vendor interfaces, a keyboard
  with consumer and vendor interfaces) into two controllers after the probe has
  churned memory past 4 GiB, unplugs and plugs them 40 times past the 32
  records a controller keeps, and holds two devices past the records to one line
  each; `tests/mpx2-frames`' F9 holds `alloc_below`: `notes/px120-hotplug.md`.

- **The pointer, and the mouse in a terminal program (px117).** The console
  draws a pointer, an arrow over the cell it is on, from the first motion of
  any USB mouse or tablet, and moves it by drawing two cells. A program that
  asks for button-event tracking in the SGR encoding (`CSI ? 1002 h` and
  `CSI ? 1006 h`, what yew asks for) reads its clicks, drags, wheel and
  modifiers as xterm's reports (`CSI < b ; x ; y M`, `m` for a release),
  typed into the console's input in order with the keys. The modes belong to
  the process that set them: they end when it ends, so a crashed program
  leaves no reports flowing into the shell, and they are withheld while it is
  not in the foreground group; RIS ends them too. A program on a pty is its
  master's. Other modes and encodings type nothing. kernel/mouse now merges
  motion of either sign without a checked wrap (a negative merge or
  compaction panicked). `tests/mpx6-pointer` holds the rows, `tests/mpx5-yew`'s
  Y9 a right click opening yew's menu: `notes/px117-the-pointer.md`.

- **sudo's record made on a terminal names the session leader's start time
  (px119, pax#339).** The timestamp record for a terminal is now `tty NR sid
  SID start T`, T the session leader's start time (proc_pid_stat(5)'s field
  22), as sudoers_timestamp(5) keeps it, so a later session on the same
  terminal number (a pseudo-terminal's comes back as soon as its pair is
  closed) whose leader has an earlier leader's pid is asked for the password
  again. A record of the old form matches nothing; when the leader's start
  time cannot be read, sudo asks and remembers nothing. `tests/mpx5-sudo`'s
  new `sudotty` image holds it on PAX (P8: asked again on the same pty number
  with the earlier leader's pid, stubbed, since PAX never reuses a pid; P9: a
  second sudo in the same session is not asked), and the suite's container
  rows hold it on Linux (`sudo-n-tty-reused`): `notes/px119-sudo-terminal-key.md`.

- **A command over ssh has the console's environment (px116, pax#334).**
  burrowd's configuration on every image carries one `SetEnv` line, written
  when the image is built from the variables `/etc/shrc` exports for the
  console (every one but `PATH`; `tools/system-env` writes both texts from
  the one list), so `WOLF_STD`, `LUPIN_STD` and `DEN_TLS_ROOTS` reach a
  command over ssh and `ssh HOST wolf build FILE` needs no `. /etc/shrc;`
  before it. An install and an upgrade keep the line with the LAN's
  `ListenAddress`. burrow's pin moves to its SetEnv change. B18 in
  `tests/mpx5-burrowd` holds it, the suite's image now carrying the dev
  compiler: `notes/px116-setenv.md`.

- **Pseudo-terminals (px111).** PAX has Linux's pty interface: `/dev/ptmx`
  makes a pair (the lowest free number of 256, locked until `unlockpt`), its
  slave `/dev/pts/N` (devpts, a file system of its own: 0600, the opener's ids,
  136:N) is a terminal over the console's own line discipline, now kept per
  terminal, and the master is the other end of the wire. termios, canonical
  and raw input, the echo, VMIN and VTIME, OPOST/ONLCR and IXON; the controlling
  terminal, job control, SIGWINCH and the hangup a master's last close is,
  per terminal; poll and O_NONBLOCK on both ends, 20480 bytes each way;
  TIOCGPTN, TIOCSPTLCK, TIOCGPTLCK, TIOCGPTPEER, FIONREAD; packet mode refused
  by name; `/proc/sys/kernel/pty/nr` and `max`. A steal of a terminal
  (TIOCSCTTY 1) now signals nobody, the console's too: Linux sends no signal
  there (px48's SIGHUP was the thief's own hangup, heard under a tag it had
  inherited). A new suite, `tests/mpx5-pty`, holds a probe's 286 rows as root
  and as a user, and pelt driven on a pty from its master (Ctrl-C to a job, a
  resize reaching `$COLUMNS`, a hangup ending the session), to a real Linux's
  recordings line for line, each difference named:
  `notes/px111-ptys.md`.

- **The mouse (px109).** USB mice and tablets work on PAX's xHCI stack, beside
  the USB keyboard and on the same device as one, several at once, plugged and
  unplugged while the system runs. A pointer is read by its report descriptor
  (X, Y, the wheel and buttons 1 to 5, relative or absolute, Report IDs
  honoured; what it cannot read it refuses by name on the log), with the boot
  protocol's three bytes as the fallback and, with `hidboot` on the command line,
  for every boot mouse. Its events go into `kernel/mouse`, one bounded queue a
  reader that merges motion when it fills and never drops a button transition
  while it can merge; unplugging a pointer releases its buttons. `/dev/mouse0`
  reads the queue as fixed 32-byte records, documented in
  `notes/px109-the-mouse.md`; the console's own use of it (a pointer, xterm's
  mouse modes) is the next lane's. `usbraw` on the command line logs each
  pointer's descriptors and every report. `tests/mpx6-usb` gains a session of
  QEMU's usb-mouse (twice) and usb-tablet beside the keyboard, judged row by row
  through `/dev/mouse0`, under KVM and TCG.

- **ssh into PAX (px112).** burrowd, burrow's ssh server, ships on every image
  and starts at boot: `/etc/pax-boot.d`'s hooks run before the first prompt
  (`/bin/login` on an installed system, the live entry on the stick), and
  burrowd's makes the host key at the first boot that finds none, prints its
  fingerprint at every boot, and keeps burrowd running, its log
  `/var/log/burrowd.log`. An installed system listens on the LAN (the installer
  writes `ListenAddress 0.0.0.0`); the live stick listens on loopback only.
  From another machine, `ssh pax@<address> ls` runs a command through the
  account's shell, and `git push` and `git clone` reach den's receive-pack and
  upload-pack. Keys and passwords both log in, root never, and an account left
  locked by the installer logs in neither way until its owner sets a password
  with `passwd`. A new suite, `tests/mpx5-burrowd`, drives it under KVM from a
  Linux machine on a tap: `notes/px112-burrowd-on-pax.md`.

- **Upgrade over ssh (px115).** An installed PAX that has `pax-upgrade` takes a
  newer image's archive from another machine and upgrades itself from it at
  the next boot: `pax-upgrade receive --sha256 DIGEST` (no root; kept only when
  what arrived, and what is read back, is that digest), then `sudo -k -S
  pax-upgrade arm --reboot` (root's: every refusal by name before anything is
  written, then the archive's kernel and its own boot entry on the EFI
  partition, the entry Limine's default). The next boot reads the archive from
  the root, holds it to its sha256 and makes it `/` (kernel/fstab's staged
  boot, its attempts counted on the root), and the stick's own upgrade,
  `pax-install --upgrade`, runs with the arm record as its confirmation; then
  the machine reboots into the upgraded system, which removes the staged files.
  Two staged boots at most; any problem with the archive boots the installed
  system, which puts its configuration back and says why in
  `pax-upgrade status`. `sudo` keys a record with no terminal by its parent's
  start time too, so a reused process id matches none. The README's
  "Upgrading over ssh" has the commands and what to do when it does not come
  back; the design and its measurements are `notes/px115-upgrade-over-ssh.md`.

- **The yew jobs fit their limits again (px113, pax#305).** `mpx5-yew` was
  cut at its 75-minute limit in most all-tier runs since yew's pin moved to
  `2eb9cb9b`, and `mpx5-screen` in some. Measured phase by phase in every
  attempt since 2026-11-01, the time is yew's build, which grew about half
  again (pax#327), not the boots. Both limits are now tiered by the plan's
  tier, from the measured floors with 40% headroom: 140 minutes (mpx5-yew)
  and 130 (mpx5-screen) in the all tier and a partial dispatch, 95 in pr
  and full. `tests/ci-budgets.py` holds them. No suite's rows or legs
  changed.

- **What the stick writes stays on the stick (px114).** An install or an
  upgrade made from a live stick that had booted with a network cable copied
  the stick's DHCP lease (`/var/lib/dhcp/pax.lease`) and `/etc/resolv.conf` to
  the target and listed them in its manifest, and every install carried root's
  console history, lope's store and trash can (root's home is `/`) and `sudo`'s log. The
  installer's walk of the live tree now leaves all of these out, so the
  installed system starts with none of the stick's and writes its own, an
  upgrade no longer leaves `.pax-new` copies of them beside the installed
  system's, and a lease renewed while the installer stages no longer stops it.
  The census behind the list: `notes/px114-runtime-state-stays-home.md`.

- **trash on the image (tb03).** The images carry trash, a reversible `rm` in
  wolf: `/bin/trash` moves files into the user's `~/Trash` (the FreeDesktop.org
  Trash specification's layout) instead of removing them, and `trash-list`,
  `trash-restore`, `trash-rm` and `trash-empty` list, put back, remove and
  empty what is there (`user/trash.pin` at trash `c027df83`, `tools/mktrash`,
  which builds the five static from trash's own tree, twice). The distribution
  check holds the five to the pin's digests, and `tests/mpx5-trash` types a
  session at the console, as root and as a user, against the same binaries in a
  Linux container.

- **A system call's bytes move by the block (px108).** `kernel/uaccess` copied
  every byte between a process and the kernel one volatile load and store at a
  time; it now moves each page's part with the string instructions the file
  tree already used. A pipe's 64 KiB round trip between two processes went from
  1,569 to 23,232 a second under KVM (0.04 to 0.55 of Linux's rate on one CPU),
  and every read and write of a pipe, a socket or a signal frame gains the
  same. A new suite, `tests/mpx5-rates`, times the rates a clone leans on
  (system calls, a pipe's round trip, the file tree's creates and lookups,
  anonymous memory) on PAX and on the host's Linux, holds the pipe's to a floor
  under KVM, and prints every other ratio. The measurements behind it found the
  console's slow clone of a large repository to be den's own work on one CPU,
  not the kernel's: `notes/px108-den-on-one-cpu.md`.

- **Passwords (px106).** PAX has passwords: `/etc/shadow`, root's and
  mode 0600, one line an account, locked by default, a password stored as
  wolf-std's scrypt in crypt(5)'s `$7$` form (N = 2^17, r = 8, p = 1). Four
  programs in wolf share `user/auth`: `passwd`, `login` (the installed
  console, pid 1), `su` (the target's password, one try) and `sudo` (your
  own, three tries, a 5-minute timestamp a reboot forgets, `-S`, `-n`, `-k`,
  `-K`, `-v`). The shipped policy is Ubuntu's shape, `%sudo ALL=(ALL:ALL)
  ALL`: the installer makes its user a member of group `sudo` (gid 27), and
  an upgrade adds the installer's account to it. No image ships a password;
  while no account that can reach root (root and the members of `sudo`) has
  one, the console lets root in with no password and says so. The guided
  installer asks for root's and the user's passwords; an upgrade never
  touches `/etc/shadow`. `tests/mpx5-sudo` holds the sessions typed at PAX's
  console to Ubuntu 24.04's own `login`, `su`, `sudo` and `passwd`, and
  `tests/mpx6-install` holds the upgrade's group and the first login through
  sudo. Enforced for honest programs; not a boundary against an attacker.

- **The clock reads forward (px107, pax#293).** `clock.now_ns` no longer panics
  `overflow ./clock/clock.lu:313` in a long soak, and no longer jumps 42.9 s
  ahead first. QEMU's HPET answers one 8-byte load of its 64-bit main counter as
  two 4-byte reads, the low half first, so a load across a rollover of the low
  word read 2^32 ticks ahead and the next one 2^32 behind (measured: 14% of
  forced crossings under TCG, 0.5% under KVM). The clock now reads a 64-bit HPET
  high, low, high until the highs agree, as IA-PC HPET 1.0a §2.4.7 says; takes a
  reading of a 64-bit counter below the last as no time passing, counted, while
  one of a narrower counter still counts forward across its rollover; and bounds every
  step's arithmetic, so no overflow is left to trap. A session kernel prints one
  `clock:` line at its end when any reading was refused. Four new legs in
  `tests/mpx6-metal` (`clock-behind`, `clock-torn`, `clock-32`, `clock-pmwrap`)
  hold it, each red first where the fix is.
- **The tick is as long as the clock says (px107, pax#308).** The LAPIC timer's
  calibration read the clock, then the count, and the count, then the clock, so
  the time the reads took counted against the clock alone: under TCG the rate
  came out 0.4% to 2.3% low, the tick that much short, and every timeout counted
  in ticks that much early, which put `mpx4-dhcp`'s expiry DISCOVER over a second
  before the lease ran out. Each end now reads the count and the clock back to
  back after a warming read, so the reads cancel; the windows are taken until two
  agree within 0.1%, and one whose clock interval is not the PM timer's within
  0.5% is set aside, by name on the console, so a clock that stands still or a
  count that jumps inside one window (a boot under KVM once calibrated at 1.433
  times the rate) no longer sets the tick. `mpx4-dhcp`'s D11 holds the tick clock
  to the clock over the run, and `tests/mpx6-metal`'s `timer-stall`,
  `timer-stall-nopm` and `timer-stall-shared` the tick to the PM timer after a stall in the calibration (one the
  PM timer shares too),
  each red first where the fix is.

- **Push from the console (px104).** den pushes to GitHub from the console of
  every image, over HTTPS and over SSH. Names resolve: the kernel now answers
  what a C library's resolver asks of a datagram socket (`sendmmsg`, SOL_IP's
  `IP_RECVERR`, FIONREAD and an empty error queue), so den and burrow find a host
  through `/etc/hosts` and the DNS server the lease names, as on Linux. The images
  carry burrow, the org's ssh client, as `/bin/ssh` and `/bin/burrow-keygen`
  (`user/burrow.pin`, `tools/mkburrow`); Mozilla's root store as curl extracts it,
  `/etc/ssl/certs/ca-roots.der` (`user/roots.pin`, `tools/mkroots`), which
  `/etc/shrc` names as `DEN_TLS_ROOTS`; GitHub's published host key in
  `/etc/ssh/ssh_known_hosts`; and den at `ac2332bf`, its smart-HTTP transport,
  config writes and terminal decorations. den's two service wrappers moved onto
  PATH as `/bin/git-upload-pack` and `/bin/git-receive-pack`, and `/etc/shrc` no
  longer exports DEN_UPLOAD_PACK or DEN_RECEIVE_PACK, so den over ssh sends git's
  own command (an edited `/etc/shrc` is kept by an upgrade: the README names the
  two lines to delete). A new suite, `tests/mpx4-console-push`, types clone,
  commit, push, a witness fetch and the deletion at the console against fixtures
  that answer as github.com, held to git's answers on Linux, with every transcript
  scrubbed before it is written and scanned for the secrets after.

- **The networked console (px105).** `kmain_console`, the kernel every shipped
  image boots, starts the network: a virtio device or one of Intel's gigabit
  controllers (QEMU's igb, the I225-V and I226), the protocols over it, and
  loopback with no device at all. It takes its address as `/etc/pax-net` says:
  `dhcp` (the release and dev images ship `dhcp wait=10`) or, new, `static
  <a.b.c.d>/<prefix> [gateway …] [dns …]`, honoured by the session kernels too.
  A missing device, a cable with no link or a server that never answers never
  stops the boot, and one line says how long the console waited and the bound it
  held itself to. Under `quiet` the DHCP client's routine lines (a renewal among
  them) stay off the console. den's git:// remotes work at the console now, and a
  new suite, `tests/mpx4-console-net`, holds each of these, a quiet renewal
  against dnsmasq and den's clone over https from den's own fixture.
  `tests/distribution-net` is the stick's leg for the metal target's I225-V.

- **wolf lsp on PAX (px99).** The dev image's `/usr/bin/wolf lsp`, the compiler's
  language server (a transport of three threads, a thread for each diagnostics
  publication, channels over futexes and a 100 ms debounce on a timed wait),
  runs on PAX unchanged and asks nothing PAX did not already serve. A new suite,
  `tests/mpx5-lsp`, and its CI job start it the way an editor's client does,
  from `user/elf/lspc.c` (C with no libc: three pipes and an exec-status pipe,
  `fork`, `setpgid`, one `poll` over the terminal, the pipes and a SIGCHLD
  self-pipe), type a session (a file with a type error opened, its diagnostic,
  an unsaved fix and the diagnostics cleared, `shutdown`, `exit`) and a hung
  server killed by its process group, as root and as `pax`, and hold every
  frame both ways byte for byte to the same programs on Linux.

- **The wire on metal, part one (px89).** A DHCP client in the kernel
  (`kernel/dhcp`, RFC 2131): when the image's `/etc/pax-net` says `dhcp`,
  kmain_sockets and kmain_session take the address, netmask and default
  route from a lease, write `/etc/resolv.conf` (a `nameserver` line per
  server) and `/var/lib/dhcp/pax.lease`, renew at T1 by unicast, rebind
  at T2 by broadcast, and give the address up on a NAK or when the lease
  runs out; without the file the fixed 10.0.2.15 stays, every existing
  row as it was. Intel's gigabit controllers (`kernel/gbe`): QEMU's 82576
  and the I225/I226 on the one ring model the 82576 and I210 datasheets
  share; the 82576 interrupts by MSI-X, the I225 (kasumi's I225-V, whose
  firmware gives it no interrupt line) is polled every tick. `tests/mpx4-dhcp` holds the client to
  QEMU's server and to dnsmasq on a tap (backoff, renewal, rebinding,
  expiry, a NAK), every client frame byte for byte (`tools/pcap-dhcp`);
  `tests/mpx4-igb` runs the DHCP, UDP and TCP rows again over the 82576,
  and polled. `tools/mkwire` makes the metal stick for kasumi: DHCP on the
  I225-V, the router's answer, a TCP connection, the record on the stick.

- **The console's terminal is the user's (px98).** A user logged in at the
  console got `fatal: denied` from `den status`, and `Permission denied`
  from `echo x > /dev/stdout`, because the terminal stayed root's, mode
  0600. `/dev/stdout` reopens it (`/proc/self/fd/1`), and den's `status`
  writes its report by opening `/dev/stdout` by name. The kernel now keeps
  an owner and a mode for the console's terminals (the console's own
  descriptors with `/dev/ttyS0`, `/dev/tty0`, `/dev/console`): root's and
  0600 at boot, set by `chown` and `chmod` as a file's are. The installed
  login gives the terminal to the account before it drops to it (the
  user, its primary group, 0600, as `login(1)` does), and root's login and
  the live login take it back. `/dev/tty` and the rest of `/dev` stay
  fixed. `tests/mpx5-den` logs in through the installed login as `pax` and
  runs den at the terminal, under `/tmp` and on the ext2 home.

- **den on PAX (px90).** den, version control in wolf that reads and writes
  Git's repositories byte for byte, is `/bin/den` in the dev and release
  images and on the disk `pax-install` writes, with `/bin/git` a symbolic
  link to it (`user/den.pin` at den `13bc2caa`, built twice by den's own
  builder, `tools/mkden`; installed by `tools/install-den`). den reads no
  argv[0] yet, so `git` answers exactly as `den`. `tests/mpx5-den` types
  every local verb at the console as root and as `pax` in repositories on
  an ext2 `/home`, each verb's status, output and error byte-identical to
  the same den on Linux, nine of them through `git`; Linux's git reads the
  repositories back from the disk. `tests/distribution-den` commits on a
  disk the installer wrote, reboots, and reads it back clean, every object
  file Linux's bytes. The images now carry `/usr/share/zoneinfo/UTC`, the
  bytes of `/etc/localtime`: den prints a date only from the zone database.

- **SATA disks (px75b).** `kernel/ahci` drives AHCI controllers (PCI
  class 01.06.01), written from the Serial ATA AHCI 1.3.1 specification,
  ATA Command Set 4 and Serial ATA 1.0a's FIS layouts: the BIOS/OS
  handoff, each implemented port idled (no global reset), a COMRESET when
  the link is down, ATA disks driven and ATAPI and port multipliers named
  and skipped; IDENTIFY DEVICE's model, serial and firmware in ATA's byte
  order, LBA48, 512-byte logical sectors (4Kn refused by name, 512e's
  physical size reported); READ and WRITE DMA EXT up to 128 KiB a command
  (32 PRDT entries of one page, bounce pages below 4 GiB when the
  controller has no 64-bit addressing), FLUSH CACHE EXT, task-file errors
  and timeouts as -EIO by name; one slot, polled. Disks are `sda`, `sdb` …
  in controller and port order, major 8, as the Linux guest names them,
  with nodes, `/sys/block`, the ioctls, `/etc/fstab` by `PARTUUID=` and `/`
  on an AHCI partition. `/sys/block/<disk>/device/model` and `serial` for
  AHCI and NVMe disks, from IDENTIFY and Identify Controller (the
  installer's inventory reads them). One boot line a controller and one a
  disk for a photograph. Until px76's clock merges the waits run on the
  PIT; where it does not count, each controller is refused by name.
  `tools/qemu-run --ahci` and `--boot-ahci`; `tests/mpx6-ahci`, every row
  held to Linux 7.2.4 on QEMU; CI runs mpx5-users with `/` on AHCI in a
  job of its own.

- **NVMe disks (px75).** `kernel/nvme` drives NVM Express controllers
  (PCI class 01.08.02), written from the NVM Express Base 2.0c, PCIe
  Transport 1.0c and NVM Command Set 1.0c specifications: reset (firmware
  leaves a controller it probed enabled), the admin pair, Identify, one
  I/O queue pair of up to 64 entries, polled; READ, WRITE and FLUSH in
  512-byte sectors through kernel/block, up to 128 KiB a command (PRP1,
  PRP2, a PRP list); 4096-byte namespaces in their own blocks; the
  controller's errors as -EIO with the specification's names; a normal
  shutdown at the end. Each namespace is `nvme0n1`, its partitions
  `nvme0n1p1` …, all on major 259, as the Linux guest names them; nodes,
  `/proc/partitions`, `/sys/block`, the ioctls, raw I/O, `/etc/fstab` by
  `PARTUUID=` and `/` on an NVMe partition booted from the controller. One
  boot line a controller (PCI ids and slot, Identify, the queue depth and
  grant) for a photograph of a real machine's screen. `tools/qemu-run
  --nvme` and `--boot-nvme`; `tests/mpx6-nvme`, every row held to Linux
  7.2.4 on QEMU, the disks the two leave byte for byte the same; CI's
  full tier runs mpx5-users with `/` on NVMe.
- **The kernel's assembler seam and the clef package (as02b).**
  `tools/build-kernel` honours one explicit `WOLF_AS` for all seventeen
  assembly objects a kernel has per tier: wolf's own `--assembler` seam
  (wolf-lang#957) for the sixteen `kernel/wolf.pkg` lists, and the same
  as-shaped call, `PATH --64 -o start.o boot/start.S`, for the entry. A
  selected assembler's failure, missing output or non-ELF64 output stops
  the build by name with no second try; unset or empty, every call is the
  one it was (`tests/kernel-as`, both tiers' traces held to trunk's). wolf
  0.2.35 has no `--assembler`, so with `WOLF_AS` set it is refused by name
  rather than build half a kernel through clang; the seam is measured with
  wolf-lang `9f2cff44` from source (`tests/kernel-as.d/wolf.pin`). Through
  it GNU as 2.42 and clef give one kernel byte for byte (native
  `ca5d0e25…`, release `76f6e210…`), which wolf 0.2.35 builds too through
  as01's shims. clef is packaged static for the image (`user/clef.pin`,
  `tools/mkclef`: 15,370,648 bytes, `a90a4ca8…` on kasumi and on CI's
  runner, ET_EXEC with no interpreter and no shared library, built from the
  image's wolf archive and linked against its runtime) and qualified on PAX
  (`tests/mpx5-clef`): over a copy of clef's 43-source census corpus, the
  ISR's expansion and nine refusals it prints on PAX what it prints on
  Linux and writes what the host's clef writes, byte for byte, and its
  objects are GNU as's by clef's structural rule. Opt-in only (`tools/mkdev
  --clef`); no default moves. New CI jobs `kernel-as` and `mpx5-clef`.

- **The wolf games on PAX (gm01).** The console's font draws every
  code point the wolf games' rich tiers use: `boot/font.S` holds 551
  glyphs and a code-point map (`pax_font_ranges`), the braille block and
  the block elements generated by `tools/mkfont` and held to Spleen's
  own glyphs bit for bit, the other code points Spleen's, and two Spleen
  lacks drawn for PAX (`font/pax-extra.bdf`); `kernel/screen` keeps a
  glyph number of up to 16 bits a cell and draws `?` for anything else
  above U+00FF. The installer's games are pack, cub and trail
  (`user/install/games.txt`), built alike by `tools/mkgames` (static
  glibc, the engine's archive and toolchain by digest; `tools/mkpack`
  retired), each installed with its source and its engine's
  (`engine.source.tar.gz`). `tests/mpx6-games` holds each game's title and
  one replayed scene on PAX's screen to the same binary's frame on Linux,
  cell for cell, types a short run of each at the PS/2 keyboard (pack's
  parry on Shift+Down), and withholds the font row to show the plain tier
  and the `?`s. The rich tier is the games' `--tier rich`; a bare start
  reads `TERM=linux` as a plain console (R-gm01-4).

- **The linker respin (px80, pax#172).** The dev ISO's static `ld.lld`
  is lld 18.1.8, built from LLVM's release tarball (sha256 `0b58557a…`,
  signed by LLVM's release key) by `notes/px80/build-lld.sh`: X86 only,
  static, clang 17 with libc++, libc++abi, LLVM libunwind and compiler-rt,
  and zlib and zstd built in, so it reads compressed debug sections.
  px60's lld 17.0.6 could not link the release tier's kernel
  (`R_X86_64_REX_GOTPCRELX out of range: -2147483652`, the high-half
  image); 18.1.8 links it, byte for byte as Ubuntu's lld 18.1.3, which
  CI uses, links it. `user/wolf-link.sums` moves one line
  (`ld.lld`, `9fa7191f…`, 68,594,984 bytes); the `cc` front end and the
  musl sysroot are unchanged. CI holds the record (W0 link,
  `tests/mpx5-wolf.d/verify-link`: its shape, and `cc` rebuilt from
  `notes/px60/cc.rs` to its recorded bytes). The kernel is unchanged.

- **Block device nodes, the block ioctls and a second disk (px79,
  pax#144).** kernel/vblk drives up to four virtio disks in PCI slot
  order (and takes VIRTIO_BLK_F_GEOMETRY); kernel/block keeps a device
  table per disk, names them `vda` to `vdd` with Linux's numbers
  (254:16k+N to partition 15, 259 and the lowest free minor past it),
  and reads each one's partition table. `/dev` lists a block special
  file for every disk and partition, in memory, `brw-------` and root's
  as devtmpfs makes them with no udev. kernel/files serves open (O_EXCL
  an exclusive open, O_DIRECT, O_SYNC, O_DSYNC taken), read, write,
  pread64, pwrite64, writev, lseek, fsync, fdatasync, flock, sendfile and
  splice onto a node, raw through a bounce frame at any length and
  offset, as the guest answers (short across the end, ENOSPC past it,
  EPERM on a read-only disk); the ioctls BLKGETSIZE64, BLKGETSIZE,
  BLKSSZGET, BLKPBSZGET, BLKIOMIN, BLKIOOPT, BLKALIGNOFF,
  BLKDISCARDZEROES, BLKROGET, BLKBSZGET, BLKROTATIONAL, BLKGETDISKSEQ,
  HDIO_GETGEO, and for root BLKFLSBUF, BLKRRPART (EBUSY while a partition
  is open, mounted or held exclusively) and BLKPG's add and delete;
  every other request ENOTTY with one line. kernel/procfs serves
  `/sys/block` and `/sys/class/block` beside `/proc/partitions`.
  `mount(2)` takes a node's path and `/proc/mounts` prints it; fstab's
  `/dev/vdb2` mounts. `tools/qemu-run` and `tools/qemu-halt` take
  `--drive FILE[,ro][;DEVOPTS]`, repeatable. `tests/mpx6-nodes` (new)
  holds every row to Linux 7.3.0 on QEMU with the same disks and probe
  (`user/elf/nodes.c`, `tools/mknodes`, `tools/linux-nodes`).

- **The journal for `/` (px68, pax#150).** The root is ext3: `tools/mkdisk
  --gpt --root` makes it with the pinned `mke2fs -t ext3` (`--no-journal`
  for ext2; `--journal` for the plain path), and kernel/journal (new)
  writes its metadata through the journal in jbd2's documented v2
  layout: descriptor blocks of 8-byte tags, escaped blocks, revocation
  blocks, commit blocks with the close's time; each commit's data first
  (data=ordered), then the log, a FLUSH, the commit block, a FLUSH;
  commits at the flusher's 5 s turn, the syncs, a remount read-only, the
  unmount, the halt, and a call's start at 128 blocks; a checkpoint
  before the log could not hold the largest transaction, and at every
  unmount, which empties the log. A block logged and then freed is
  revoked; a freed block is not reused before its transaction commits.
  kernel/ext2 serves has_journal and needs_recovery (set while mounted,
  the state left clean, as Linux 7.3.0 leaves it), replays a log with
  transactions before the volume is used, in e2fsck's rules (measured on
  journals `tools/mkjournal` writes), with one line, the log left for
  the next boot when a replay stops short; names every
  incompatible and read-only-compatible feature it refuses, in Linux's
  words; statfs leaves the journal out. The root's line says `ext3,
  read-write, data=ordered`, the mount tables `ext3`; `rootfstype=ext3`,
  fstab's and mount(2)'s `ext3`. kmain_console takes `init=PATH`.
  `tools/root-crash` is gated: each killed disk replayed by PAX and by the
  host's `e2fsck -fy`, held to the last commit's bound; 24 kills give 0
  counts, 0 orphans, 0 worse (ext2: 4 counts), and a torn commit drops
  its transaction. `tools/jorder` reads a commit's order from QEMU's trace.
  `tests/mpx6-journal` (new); `tests/mpx6-root` on the journalled root
  against an ext3 guest (Linux 7.3.0), R8e keeping px67's ext2 power cut.

- **Root on the disk (px67).** `/` can be the ext2 partition of the
  disk that boots. `tools/mkdisk --gpt --root ARCHIVE` installs an
  image's archive onto partition 2 at build time (`mkdisk --from` with
  an `--attrs` file generated from the archive's own headers, the
  kernel's mount points added), leaves the initramfs off the ESP
  (R-px67-2) and puts `root=PARTUUID=<partition 2> rw` on Limine's
  command line. The kernel reads `root=` in Linux's spellings
  (`/dev/vda2`, `vda2`, `0xfe02`, `fe02`, `254:2`, `PARTUUID=` in either
  case, `UUID=`, `rootfstype=ext2`, `ro`, `rw`; read-only when neither
  is given, as Linux 7.2.8 answers) and mounts the volume as `/` before
  the first program: kernel/tree's root becomes the volume's, `..` at
  the root is the root, getcwd, chroot and absolute paths resolve on
  it, and programs are exec'd from it; /dev, /proc and /sys are the
  kernel's over the disk's directories; `/etc/fstab`
  (`user/fstab-root`) names `/` first and mounts a tmpfs at /tmp
  (R-px67-1). `/proc/self/mounts`, `/proc/<pid>/mountinfo`,
  `/proc/mounts` (a link) and `/etc/mtab` (the image's link) read as
  Linux's do. `mount(2)` and `umount2(2)` are served for root: `/`
  remounted read-only and read-write, a volume or a tmpfs mounted at a
  directory and unmounted, Linux's errors, EPERM for users, MNT_DETACH
  refused by name (no program asks: the census). The end now ends
  every process left (at init's end, after a second for what ends of
  itself): SIGTERM, a grace of 2 s, SIGKILL (R-px67-4), init included,
  then every volume unmounted in reverse mount order, `/` last and
  marked clean, and the disk's books before init's line; kmain_session gains the disk and the end as
  kmain_console has them. A power cut leaves `/` not clean and the next
  boot mounts it read-write saying so once (R-px67-5). `tests/mpx6-root`
  holds it to Linux booted the same way under QEMU and to e2fsprogs;
  `tools/qemu-rootdisk` boots any suite's ISO again from a disk with `/`
  on it; `tools/root-crash` counts what a power cut at random points
  leaves (reported, not gated).

- **The pins at 0.2.35, and boreutils' new utilities (px65).** The
  kernel is built from wolf 0.2.35 and lupin 0.1.56 with no source
  change: every kernel's `.text` is 80 bytes longer, the freestanding
  runtime's new `__wolf_rt_list_reserve`, and no other section moved.
  pelt, lope, aspen, lobo and boreutils at their 0.2.35 trunks (lobo's
  release image at v0.1.5, which pins its own wolf: `user/lobo.pin`
  names two digests, R-px65-3; its Linux side reads the image's account
  files, R-px65-4); `su`, `sigwolf` and `edwolf` at 0.2.35 and wolf-std
  `78b9d3c`, the base image's std at `78b9d3c`; lupin from the v0.1.56
  release's own static musl archive by digest (R-px65-1); the dev
  compiler the v0.2.35 tag built for musl with no patch, its release
  line (R-px65-2). boreutils' fourteen new utilities (bu30's small file
  tools, bu31's text tools) are in `/bin`, every call they make served
  but glibc's 273 and 334, and a typed session per group as root and as
  `pax` is byte-identical to the container's but for the console's name
  (`tests/mpx5-bore`). Found: PAX serves no `/proc/<pid>/maps`, which
  0.2.35's runtime reads at start through glibc for the main thread's
  stack guard (sigwolf's `~X:` row, R-px65-5).

- **The partition table, and a disk that boots (px66).** `kernel/block`
  reads a GUID partition table as the UEFI specification 2.10 lays it
  out (the protective MBR, both headers with their CRC32s and the
  entry array's, entries of 128 bytes or a larger multiple of 8), and
  an MBR-only disk's four primary records (R-px66-1), every check a
  named refusal said once; a primary that fails is replaced by a good
  backup, said once. Each partition is a device of its own (`vda1` …,
  Linux's names and numbers: 254:N to 15, then 259 from 0), a window of
  sectors over its disk: every request offset by its start and refused
  past its end, by name, before it is made. A disk and its partitions
  never mount at once. `/proc/partitions` serves them in Linux's layout,
  and `/etc/fstab` names a volume by `/dev/vdaN`, `PARTUUID=`,
  `PARTLABEL=`, `UUID=` or `LABEL=`. A read-write mount now writes the
  mounted state to the disk at once, and a halt writes the clean state
  only after every other block is flushed, so a power cut at any moment
  leaves `not clean` (a fix: px63's write-back left `clean` until the
  flusher's first turn). `tools/mkdisk --gpt` makes one reproducible
  disk with an EFI system partition (Limine, the kernel, the
  initramfs; FAT32 by pinned dosfstools), the ext2 `/home` and a BIOS
  boot partition with Limine's stage 2, and QEMU boots it with no
  CD-ROM under SeaBIOS and OVMF (`tools/qemu-run --boot-disk`). PAX's
  answers equal the Linux 7.2.8 guest's on eleven fixtures but two named
  drifts where Linux departs from the specification (it reads a backup
  header only when booted with `gpt`, and no entry larger than 128
  bytes) (`tests/mpx6-part`). The playground is one file,
  `pax-disk.img`. `/` is still the initramfs in memory (px67).

- **grep is scent (px64).** `/bin/scent` is scent at `b6f63a4` (grep in
  wolf, M1: byte-identical to GNU grep 3.12 in the C locale on its M1
  options but for rulings #115 to #117 and eight rows blocked upstream),
  the unmodified static binary `tools/mkscent` builds twice to one digest
  by scent's own toolchain (`user/scent.pin`); `/bin/grep` is a symbolic
  link to it and `/bin/egrep` and `/bin/fgrep` its wrappers, run by
  `/bin/sh` (pelt) through `#!`. An image's archive can carry a symbolic
  link now: `tools/mkinitramfs` writes cpio's link entry for
  `/PATH->TARGET` and the kernel's tree adopts it at boot (R-px64-1). A
  typed session as root and as `pax` is byte-identical to the same
  binaries in a Linux container and holds 49 rows to GNU 3.12's answers
  (`tests/mpx5-scent`); no kernel change but the archive's links. The dev ISO carries
  scent too (`notes/px64/dev-iso/`).

- **A disk (px63).** A virtio block device (`kernel/vblk`, polled, on
  px20's transport), a block layer with a 512-buffer cache
  (`kernel/block`), and ext2 read and written (`kernel/ext2`: groups,
  bitmaps, inodes and their indirect blocks, linear directories, fast
  and slow symbolic links, owners past 65535, times past 2038) as the
  tree's second store: a volume's inodes behind the same operations,
  mounted on a directory of the memory. The kernel mounts what the
  image's `/etc/fstab` lists before the first program (`user/fstab`: the
  disk at `/home`, R-px63-1), write-back with a flusher every 5 seconds
  (R-px63-3), and writes every volume clean at the halt and at root's
  `reboot(2)`, which resets the machine. `fsync`, `fdatasync`,
  `syncfs`, `sync`, `statfs` and `fstatfs` serve it. A host-made image
  reads on PAX as on Linux 7.2.8 line for line, a write session leaves
  Linux's tree and an `e2fsck -fn`-clean disk, and a note outlives a
  reboot (`tests/mpx6-blk`, `tests/mpx6-ext2`). `tools/mkdisk` makes
  reproducible images with e2fsprogs from a container pinned by digest.

- **Mappings, FIFOs and locks (px62).** `mmap` maps a file of the tree:
  privately (the file's own frames read-only, a page copied at its first
  write, so a page not yet written shows a later `write` as Linux's does)
  or shared (every mapping, a forked child's and the file's `read` and
  `write` are one set of bytes; `msync` has nothing to write), and shared
  memory (`MAP_SHARED|MAP_ANONYMOUS`, `/dev/zero`) across `fork`; a page
  past a file's end is SIGBUS, and a file cut under its mappings is
  unmapped past its new end in every process. `mremap` with
  `MREMAP_MAYMOVE` grows in place or moves without copying a byte
  (`MREMAP_FIXED` and `MREMAP_DONTUNMAP` refused by name), so the musl
  wolf's allocator grows its blocks on PAX as on Linux. `mkfifo` and
  `mknodat` make FIFOs, opened by fifo(7)'s rules, and `flock` locks
  open files. Two static probes print the same lines on PAX and Linux,
  as root and as a user (`tests/mpx3-maps`), and pelt's FIFO row runs as
  on Linux: 22 of 22 (`tests/mpx5-pelt`). The process area grows to
  49,152 bytes for the mapping records. A slot's kernel stack is zeroed
  when it is made: a stack frame that had held a program's code kept
  QEMU's translations of it under TCG, and that slot's every system call
  ran about sixty times slower.

- **wolf in a separate dev image (px60).** A patched musl-static wolf
  0.2.34 runs its checked machine on PAX, with a pinned std tree and
  root/user sessions compared to Linux. The patch makes locale creation
  portable and gives opaque pthread handles explicit transfer ownership;
  the compiler source changes are attached here, not landed upstream.
  `conform-run --json --checked` is the checked machine; `wolf run
  --checked` remains native. Native object emission works without a
  linker. A static LLVM linker and a small link-only cc front end also
  build hello, loop and signal on PAX as pax, with native output matching
  Linux; musl's CRT/libc are binary inputs, with debug metadata decompressed.
  The base image is unchanged.

- **The console for an editor (px59).** PAX's framebuffer console draws
  what an editor writes as a Linux VT draws it: cursor addressing (CUP,
  HVP, CUU/CUD/CUF/CUB, CNL/CPL, CHA/HPA, VPA), ED and EL in the current
  rendition, DECSC/DECRC, the alternate screen (`?1049h/l`, kept in the
  upper half of each cell: no memory), cursor visibility, SGR 22 and 27,
  the bright backgrounds and the 256 colours, OSC strings consumed, and
  the VT's answers to DA1, DECID and the cursor-position report typed
  into the input once the keyboard is typed at. The keyboard gives the
  function keys, the modified arrows and left Alt as ESC, as the VT
  does. Each class measured black-box on kasumi's kernel's VT under QEMU
  and held there case by case; yew typed at the keyboard draws on the
  screen exactly as `tools/screen-ref` draws its bytes, and yew suspends
  and continues byte-identical to Linux. A new suite, `tests/mpx5-screen`;
  `tests/mpx5-yew` gains Y6 and Y7; `tools/ps2-session` types at the PS/2
  keyboard and takes screens while a program runs.

- **yew on PAX, the census (px58).** yew, the modal editor in wolf
  (`user/yew.pin`: yew `77c1083`; `tools/mkyew`, `tools/mkpelt`'s shape,
  static `c2daa653…`, 16,101,824 bytes), draws, edits and saves on PAX's
  console: a session typed as `pax` (`G`, `O`, `delta`, ESC, `:w`, `:q`)
  is byte-identical over COM1 to the same binary on a Linux pty, frames
  and all. What yew asks of a terminal was measured on Linux under
  `strace -f` (50 calls, three ioctls, four termios shapes, the escape
  classes by name) and asked of PAX's console by a probe in wolf
  (`user/termwolf`, with raw ioctls in `tio.S`): every call served but
  `set_robust_list` and `rseq` (-ENOSYS, as ever), every termios bit kept,
  the timed reads, the output processing, the window and SIGWINCH served;
  the gap table in `notes/px58-yew-on-pax.md` §D. One gap closed:
  the keyboard's arrows, Home, End, PgUp, PgDn, Insert and Delete give the
  sequences a Linux virtual terminal gives (measured on kasumi's kernel's
  VT). The framebuffer's escape interpretation (cursor addressing, the
  alternate screen, cursor visibility, SGR 22 and 27) is px59's. A new
  suite, `tests/mpx5-yew`.

- **The pins at 0.2.34, aspen and lupin on PAX (px57).** The kernel is
  built from wolf 0.2.34 (lupin 0.1.55 for `tests/mkw`), and `su` and
  `sigwolf` from 0.2.34 with wolf-std `3bacc5f`: no kernel source moved
  and no section of any kernel moved by a byte; every recording held at
  the first boot. A probe of 0.2.34's calls (`user/edwolf`: `os_fork`
  and its `busy` rule, `os_signal_wait_fds`, the mode's bits 5-7 and
  `os_term_restore_at_exit`, `fs_sync`, `fs_sync_dir`, the exclusive
  create, `fs_realpath`, `os_clock_ns`) and one of s253's at the
  system-call level (`user/elf/hostq.c`, pax#107) run in mpx5-jobs' new
  `eds` image, byte-identical to real Linux under QEMU as root and as
  `pax`, but for rows named PAX's own: the monotonic clock's 10 ms grain,
  the kernel's name, and a set of the core limit, which PAX refuses.
  aspen (`user/aspen.pin`, `tools/mkaspen`: tree(1) in wolf) is
  preinstalled as `/bin/aspen`, and lupin (`user/lupin.pin`,
  `tools/mklupin`: wolf-interp's release tag built static for
  x86_64-unknown-linux-musl, ET_EXEC; ruling #110, lupin in the base
  image) as `/bin/lupin` with four programs in `/usr/share/lupin`; two
  new suites, `tests/mpx5-aspen` and `tests/mpx5-lupin`, type each at
  pelt as root and as `pax`, byte-identical to the same binaries in a
  Linux container. Every call either makes is one PAX serves.

- **lope on PAX (px54, ruling #91 R4).** lope (`user/lope.pin`: lope
  `5ac37df`, lp00; `tools/mklope`, `tools/mkpelt`'s shape, from
  `PAX_LOPE_REPO` since lope is private) is preinstalled as `/bin/lope`,
  and pelt moves to `90d7c64` (sh21: `command_not_found_handle` in the
  current shell, interactive only). The console shell runs lope's hook
  before its first prompt: `/bin/env ENV=/etc/shrc /bin/sh -i -m`, with
  `/etc/shrc` (`user/shrc`) `eval "$(lope init pelt)"`. A new suite,
  `tests/mpx5-lope`, types `cd`, `lope list`, a bare word that jumps,
  `g -`, `g`, `gi`'s numbered menu, real commands, a word with no match
  (127) and a second shell reading the store the first wrote, as root and
  as `pax`, each byte-identical to the same binaries in a Linux container
  (L1) and each row held as its own witness (L2, L3). No kernel change:
  lope's 23 calls on Linux are all ones PAX serves (`set_robust_list` and
  `rseq` -ENOSYS, as for every static glibc program). The store is in
  PAX's in-memory tree, gone at reboot. CI checks lope out with the org's
  `WOLF_CI_TOKEN` and says so by name when the token is absent.

- **Exec from the tree, and `#!` (px56).** `execve` loads any file of
  the tree its mode allows (pax#95): a program copied, written,
  rewritten in place or unlinked while open since boot runs, read
  through the tree a page at a time (the archive's contiguous read was
  measured and not kept); the mode rule, ENOENT, ENOTDIR, ENAMETOOLONG,
  ELOOP and **ETXTBSY** (a file open for writing is not run; a running
  program's file is not opened for writing or truncated) as Linux
  answers, as root and as a user. `#!` lines as Linux reads them
  (pax#96): the interpreter, one argument, the script's path appended,
  argv[0] dropped, five scripts deep, the line's 256-byte bound, blanks,
  tabs, carriage returns and NULs where Linux puts them; a file with no
  ELF magic and no `#!` answers ENOEXEC with no `refused:` line, so a
  shell runs it itself (the maintainer's `./Script/greet.sh` prints
  `hi`). `execveat` (322) with AT_EMPTY_PATH and AT_SYMLINK_NOFOLLOW;
  `/proc/self/exe` reads the program's path as an fd/ entry does
  (`(deleted)` included); a program's name is the path's last
  component, as Linux's comm. Measured by `user/elf/execs.c` and a typed
  pelt session in mpx5-jobs' execs image (J12), byte-identical to real
  Linux under QEMU and a container. mpx3-tree's `~exec` row, mpx5-users'
  perm, setid and sig texts and mpx3-shell's procs refusals move with it.

- **The small fixes, two (px55).** `/dev/fd` is a symbolic link to
  `/proc/self/fd` beside the three `/dev/std*` (pax#88), measured on
  real Linux under QEMU and in a container as root and as a user
  (`user/elf/fdtab.c`). `prlimit64` answers `RLIMIT_CORE` soft 0, hard
  unlimited, as Linux boots (pax#93): PAX writes no core and sets no
  wait status's core bit. `/proc/self/limits` and `/proc/<pid>/limits`
  print PAX's limits in Linux's layout from the same table, and
  `/proc/sys/kernel/core_pattern` reads `core` (pax#94; the tree probe's
  `proc:` section). mpx4-session's and lobo-session's host ports are
  picked outside the host's ephemeral range (pax#89), as the network
  suites' have been since px52. `tests/mpx4-ready` boots every way
  whatever an earlier one did, each with its own verdict, and CI's
  `workflow_dispatch` takes `ways` (its `PAX_READY_WAYS`), so a later
  way's or leg's red is seen (pax#91).

- **The pins at 0.2.33 (px53).** The kernel builds from wolf 0.2.33
  (`kernel/wolf.pin`; lupin 0.1.54 unchanged) and `su` from 0.2.33 /
  wolf-std `cceda63` (`user/su/wolf-toolchain.toml`), with no source
  change. boreutils moves to `cc64f68` (bu28: the four refusals
  retired, the group send as one signal, `kill -L`'s row 0) and pelt to
  `be1a75d` (sh19). `user/console/groups.keys` gains bu28's rows
  (`timeout -s SEGV`, `-s RTMIN`, `-s 16`, a command dead of SEGV and of
  RTMIN, `kill -L 0`), and mpx5-jobs a `sigs` image (J11): `user/sigwolf`,
  a wolf probe of 0.2.33's five signal calls and `text(0)`, built by its
  own pin (`tools/mksigwolf`), each held byte-identical to real Linux
  under QEMU as root and as `pax`. `tools/linux-tree` runs its container
  with `RLIMIT_CORE` 0, so no core reaches the host; where the host's
  `core_pattern` pipes (kasumi, CI's runner) its core line and the
  probe's core rows are named the host's in the container's comparisons.

- **The small fixes (px52).** `eventfd2` serves EFD_SEMAPHORE (pax#82):
  a read takes 1 and leaves the rest, the waits, `poll`, epoll and the
  top as a counter's, fdinfo's `eventfd-semaphore: 1`; refused by name
  until now. `/dev/stdin`, `/dev/stdout` and `/dev/stderr` are symbolic
  links to `/proc/self/fd/0`, `1`, `2` (pax#83): `readlink`, `lstat`,
  `statx` without following and the listing's type say so, and `stat`,
  `open` and a walk go through `/proc/self/fd/N` with its rules (a
  reopen at offset 0, O_TRUNC truncating the file descriptor N names, a
  socket -ENXIO, a closed descriptor -ENOENT). Both measured against
  real Linux under QEMU and a container, as root and as a user
  (`user/net/evprobe.c`, `user/elf/fdtab.c`, `tests/mpx3-tree`'s
  shell-inout sessions). CI's `workflow_dispatch` takes `jobs_boots`,
  mpx5-jobs' `PAX_JOBS_BOOTS`, so a plant's red at a later image is
  seen in CI (pax#85). The network suites pick their host ports outside
  the host's ephemeral range: the one silent UEFI boot of mpx4-udp
  (pax#86) was QEMU refusing a forward whose port had been taken there
  between the probe and QEMU's bind; a boot QEMU refuses now names
  QEMU's line.

- **The pins at 0.2.32 (px51).** The kernel builds from wolf 0.2.32
  and lupin 0.1.54 (`kernel/wolf.pin`; from 0.2.28 / 0.1.51) and `su`
  from wolf 0.2.32 with wolf-std `d37c911` (`user/su`; from 0.2.30),
  each the release archive by digest. pelt moves to `2676879` (sh18:
  job control) and boreutils to `43ee185` (bu27: `kill` to a process
  group, `kill 0`, `kill -1`, and the new `timeout`), each rebuilt to
  the digest its lane measured. Measured on PAX against real Linux under
  QEMU and a container, as root and as `pax` (`tests/mpx5-jobs`' pjobs,
  pjobs-user and groups images): 26 of sh18's job-control sessions
  typed at pelt (`jobs`, `fg`, `bg`, `%` ids, Ctrl-Z and Ctrl-C to the
  job alone, a background reader stopped by SIGTTIN, a job's group
  killed), and `kill`'s group sends and `timeout`'s expiry, `-s KILL`,
  `-k`, `--foreground`, `-p`, a stopped command and its 124/125/126/127
  answers, each byte-identical to Linux with no kernel change: every
  call the new binaries make (`setpgid`, `getpgrp`, `kill` of a group,
  a SOCK_SEQPACKET pair and `recvfrom` for the spawn's error, threads)
  PAX already served. No existing session moved.

- **The descriptor table in /proc (px50).** `/proc/<pid>/fd`'s entries
  are magic links: looked up, followed by `stat`, `open` and a walk to
  what the descriptor is open on, read by `readlink` as Linux reads
  them (a file's path, ` (deleted)`, `pipe:[N]`, `socket:[N]`,
  `anon_inode:[…]`), listed with their access mode's bits;
  `/proc/<pid>/fdinfo` and its entries (`pos`, `flags`, `mnt_id`,
  `ino`, an eventfd's and an AF_UNIX socket's lines); `/proc/self/fd`
  and `fdinfo`; `ptrace(2)`'s read mode for another process's;
  `prctl(PR_SET_DUMPABLE)`; `stat` of `/dev/stdin` the descriptor's
  (pax#78). boreutils' `cat` now refuses an input that is its output on
  PAX as on Linux, as root and as `pax` (`tests/mpx3-tree`'s
  shell-inout sessions). A user's `rmdir` and `rename` of `/proc` and
  `/sys` -EACCES before -EBUSY (pax#80). `tests/mpx4-ready`'s nbprobe
  settles past Linux's delayed acknowledgement before its `a write of 1
  then` row (pax#79). Measured against real Linux under QEMU as root
  and as a user (`user/elf/fdtab.c`, `tests/mpx5-jobs`' fds image).

- **The small gaps (px49).** `pause` (pax#73); `rt_sigsuspend` and
  `pause` keep waiting across a stop and when another thread takes the
  signal (pax#75); TIOCSTI, TCFLSH and TCSBRK on the console (pax#74);
  SIGTTOU for a background group's `sendfile` and `splice` to the
  console under TOSTOP (pax#76); `fstat`'s owner of an AF_INET or TCP
  socket and an accepted end (pax#58); `faccessat2`'s
  AT_SYMLINK_NOFOLLOW and AT_EMPTY_PATH (pax#60); `fallocate`'s
  KEEP_SIZE and PUNCH_HOLE, the other modes answered as tmpfs answers
  (pax#63); a user's `unlink("/dev")` -EACCES (pax#70); and
  `tests/mpx3-shell`'s procs-user a row of its own a broken `as` turns
  red (pax#71). Each measured against real Linux under QEMU as root and
  as a user (`user/elf/gaps.c`, `tests/mpx5-jobs`' gaps image). pelt's
  pin moves to `1102498` (sh17) and boreutils' to `8f0bbb1` (bu25);
  no compared session moved. bu25's `cat` cannot see an input that is
  its output on PAX (no `/proc/self/fd` links): recorded.

- **Job control (px48).** Process groups and sessions (`setpgid`,
  `getpgrp`, `setsid`, `getpgid`, `getsid`), the console as a
  controlling terminal and its ioctls (`TIOCSCTTY`, `TIOCNOTTY`,
  `TIOCGPGRP`, `TIOCSPGRP`, `TIOCGSID`; `/dev/tty` -ENXIO without one),
  `kill` to 0 and to a group, stops and continues (a stopped process
  runs nothing; its parent hears SIGCHLD with CLD_STOPPED or
  CLD_CONTINUED unless SA_NOCLDSTOP), `wait4` and `waitid` by group with
  WUNTRACED and WCONTINUED, Ctrl-C, Ctrl-\ and Ctrl-Z for the console's
  foreground group only, the background rules (SIGTTIN; SIGTTOU under
  TOSTOP and for a setting), a controlling process's end hanging up its
  foreground group, an orphaned group with a stopped member sent SIGHUP
  and SIGCONT, `rt_sigsuspend`, and `/proc/<pid>/stat`. Each measured
  against real Linux under QEMU as root and as a user, by px48's probe
  and by a job-control session typed at Ubuntu's static busybox `sh -i`
  (`tests/mpx5-jobs`), byte for byte. The console's VMIN above 0 waits
  for its bytes and VTIME times the gap after the last (pax#66), and its
  window's size follows the device typed at (pax#68). A process the
  kernel starts leads its own session with the console as its terminal
  (Linux's init has neither: named). `tools/linux-tty` and
  `tools/linux-tree` gain `--nsproc`; `tools/qemu-halt` types `^Z`.

- **Every suite as a user (px47).** The seventh lane of multi-user PAX:
  the tree, shell, boreutils, Unix-socket, TCP, UDP, speaker and lobo
  suites each run their sessions again as a user beside root's — `tree`
  and its soak, procs, the run lists, the Unix probes and lobo's
  client as 1000:1000 through `as` (`tools/mkas`), the typed sessions
  after `su pax`, lobo as `lobo` (990) in its own home — each held byte
  for byte to the same binaries run as the same user on Linux in a
  throwaway container (`tools/linux-tree --owners`, and `--runlist`,
  `--net` for the run lists), with `beep`'s refusals held to real
  root's Linux under QEMU. What only a user meets, found and fixed: a
  user's `rmdir` and `rename` of `/dev` and a name made in `/dev` are
  -EACCES before PAX's fixed answer (-EBUSY, -EROFS), and every `/proc`
  and `/sys` file now asks its mode on `open` (a user opened its 0444
  `/proc/self/cgroup` to write). A user may not bind ports 7 or 1023,
  read root's 0600 files or 0700 directories, write `/etc`, or reach
  `/dev/tty0` and `/dev/console`; a user sounds the speaker through the
  console as root does; lobo as `lobo` warns of its `user` directive and
  serves, as root it refuses it (lobo#52). pelt is pinned at `06223a8`
  (sh16, tab completion). The checks are **enforced for honest
  programs; not a boundary against an attacker**.

- **Who may signal whom, and what only root may do (px45).** The fifth
  lane of multi-user PAX: `kill`, `tgkill` and `tkill` ask Linux's rule
  (root by the effective id, or the sender's real or effective id is
  the target's real or saved one, or SIGCONT in PAX's one session), as
  does each process `kill(-1)` and `kill(0)` reach; a zombie answers by
  the rule; a handler is told its sender's real id (`si_uid`), a
  parent its child's. A port below 1024 and a raw socket are root's;
  `setpriority`, `getpriority`, `sched_setscheduler` and
  `sched_getscheduler` are new and keep Linux's rules (a user may lower
  its own priority, never raise it, and change only its own
  processes'); `chroot`, `reboot`, `sethostname`, the clock, `mount`,
  `umount2` and `mknod` of a device are refused to a user as Linux
  refuses them (root's refused by name: PAX keeps no such state).
  `/dev` gains `zero`, `full`, `random`, `urandom`, `tty` and `ttyS0`,
  every node with devtmpfs's mode and checked on `open` (the terminals
  and `/dev/dsp` 0600, root's); `/proc/<pid>` gains `cmdline`,
  `environ` and `fd/`, owned and guarded as Linux's; SO_PEERCRED is
  answered on every socket; a process that has ended is a zombie at
  once. px38's `sig` probe: 99 of its 102 sender rows to the byte (33
  before; the three left need a set-ID run, R5); its `priv` probe: 19 of
  30 lines (4 before); this lane's `rights`, 284 lines as root and 20 as
  1000:1000, every one Linux's (`tests/mpx5-users`). The checks are
  **enforced for honest programs; not a boundary against an attacker**.
- **Who may name, change and keep (px44).** The fourth lane of
  multi-user PAX: making, removing, renaming and linking a name asks
  write and search of its directory (both directories for `rename`,
  and write on a directory that changes parent) by px43's one class
  rule; the sticky bit keeps a name for its owner, the directory's
  owner and root; the four `fs.protected_*` settings are on and fixed
  (ruling #75 R7: links followed in sticky world-writable directories,
  O_CREAT opens there, hard links to what one may not read and write);
  only the owner or root may `chmod` or set explicit times (a writer may
  set them to now), and S_ISGID asked by one outside the group is
  dropped; a write, a truncation or `fallocate` by a user takes the
  set-ID bits as Linux's does; AF_UNIX `connect` asks write on the name.
  `/proc/sys/fs/protected_*` read `1`; `fallocate` (mode 0) is new. px38's
  `perm` probe, against real root's recording with the settings on:
  337 of 382 lines to the byte (291 before) — all but `execve` of a
  program written since boot (px27) and two held rows that need job
  control; its `setid` probe's 50 `bits:` lines all Linux's; `chk`
  grows to 339 lines and 65 as 1000:1000, every one Linux's
  (`tests/mpx5-users`). The checks are **enforced for honest programs;
  not a boundary against an attacker**.
- **Who may open, run and walk (px43).** The third lane of multi-user
  PAX, where it begins to refuse: one function in `kernel/files`
  (`may`) holds the class rule — owner, group, other, chosen by the
  file-system user id; the group by the file-system group id or a
  supplementary group; file-system user id 0 passes every read, write
  and search, and executes where any execute bit is set — and `open`
  (read, write, O_TRUNC, O_CREAT in a directory), `truncate`,
  `access`/`faccessat`/`faccessat2` (the real ids, or with AT_EACCESS
  the file-system ones), `execve`, `chdir`, `fchdir` and the search of
  every directory of every path walk ask it. A descriptor keeps what it
  was opened with. px38's `perm` probe, run by its five actors: 295 of
  its 382 lines are real root's recording to the byte (173 before);
  every line of the access section, and of the file and directory
  sections all but what is directory write (U4) or `execve` of a
  program written since boot (px27's limit). A new probe, `chk`,
  answers 264 of 264 lines as real root's Linux does, and 46 of 46 as
  1000:1000 — the walk, open and truncate, the access family's ids,
  `execve` by class of an archive file, a descriptor held across a
  `chmod` (`tests/mpx5-users`). The checks are **enforced for honest
  programs; not a boundary against an attacker**. Directory write, the
  sticky bit, `chmod` and `utimensat` ownership, signals and devices are
  the lanes that follow. And pax#58: a pipe, a socketpair and an
  AF_UNIX socket report their maker's file-system ids to `fstat`, as
  Linux's do (0:0 before).
- **Who a file belongs to (px42).** The second lane of multi-user
  PAX: an inode has an owner and a group (one word that only a free
  record used: an inode is the 128 bytes it was). A new file,
  directory, symbolic link or socket name is its maker's file-system
  ids, or its directory's group under a set-group-ID directory;
  `chown`, `fchown`, `lchown` and `fchownat` keep any id for root (the
  refusal of an owner that is not root is gone) and follow Linux's rule
  for a user; `stat`, `statx` and `/proc/<pid>` report owners;
  `tools/mkinitramfs` writes them and the tree adopts them, so an image
  can hold `/home/pax` owned 1000:1000 (pax#48), and boreutils' `ls
  -ln` of it is byte-identical to the same binary's on a Linux that
  unpacked the same archive. px38's `perm` probe now runs on PAX: its
  `chown` section (71 lines) and its who-owns-what-is-made section (13)
  are real root's recording to the byte, for every actor
  (`tests/mpx5-users`). **`chown`'s own rule is the only one that asks
  who the caller is**: nothing is refused on `open`, `execve`, a path
  walk, a signal or a device yet. Those checks are the lanes that
  follow.
- **Who a process is (px39).** The first lane of multi-user PAX: a
  process has eight ids (real, effective, saved and file-system; user
  and group) and up to 32 supplementary groups, kept over `fork` and
  `execve` as Linux keeps them (`kernel/cred`). `setuid`, `setgid`,
  `setreuid`, `setregid`, `setresuid`, `setresgid`, `getresuid`,
  `getresgid`, `setfsuid`, `setfsgid`, `getgroups` and `setgroups`
  follow Linux's rules for root and for a user; `getuid` and its three
  answer from the record; `/proc/<pid>/status` prints the ids, the
  groups and Linux's capability masks for them; the auxiliary vector's
  AT_UID, AT_EUID, AT_GID, AT_EGID and AT_SECURE are the process's own;
  `prctl` answers PR_GET_DUMPABLE, PR_GET_KEEPCAPS, PR_GET_SECUREBITS
  and PR_GET_NO_NEW_PRIVS. px38's `cred` probe as the first program
  writes 2,683 of the 2,684 lines the same program wrote as real root
  of a Linux (the one is the 32-group bound), and all 3,983 lines after
  first becoming uid 1000 (`tests/mpx5-users`). **Nothing is checked
  against these ids yet**: no file, signal, port or device is refused
  to anyone because of who asks, and a set-ID file's bits are not
  honoured (`execve` never raises an id). The checks are the lanes that
  follow.
- **The file changes (px36).** A file can be changed after it is
  made, as Linux's tmpfs answers: hard links (`link`, `linkat`, link
  counts, a file kept while any name or descriptor holds it), symbolic
  links (`symlink`, `symlinkat`, `readlink` of a written link, followed
  by every walk as `path_resolution(7)` says, 40 at most, `O_NOFOLLOW`,
  `AT_SYMLINK_NOFOLLOW`, `DT_LNK`), modes (`chmod`, `fchmod`,
  `fchmodat`, `fchmodat2`), times to the nanosecond (`utimensat`,
  `futimens`, UTIME_NOW, UTIME_OMIT, before 1970), and root's `chown`
  to root. An owner that is not root is refused by name (-EINVAL); so
  is a change to `/dev`, `/proc` or `/sys` (-EROFS). boreutils at bu22
  (`2ab3651`): `chmod`, `touch` and `ln` join the shell's image, and a
  typed session with them, `mkdir -m` and `cp -p` is byte-identical to
  Linux (`tests/mpx3-tree`).
- **wolf 0.2.28 (px36).** pax builds with wolf 0.2.28 and lupin
  0.1.51, by archive digest: the soundness release (#660, #665 and
  #678's direct half refused by E1010). No kernel source changes for it
  but the tour's banner.
- **The orchestra (px32).** `/bin/play`'s tune file gains a part
  format (`notes/px32-format.md`): parts declared with a name, a timbre,
  a starting level and a pan; bars numbered one by one, each part's
  events filling each bar exactly (rests, ties across bars, chords in a
  part, tuplets); tempo, `rit`/`accel` and fermatas on the bar line;
  `ppp`-`fff`, `sfz`, `fp`, hairpins (`<`, `>`, `!`); staccato,
  marcato, accent, tenuto, slur and tremolo marks. It sounds through
  px30's `/dev/dsp` only (`-s` refuses it), synthesised in integers by
  `user/play/orch.lu`: band-limited additive wavetables in a soft and a
  bright spectrum mixed by the level, inharmonic struck partials, noise
  through filters, envelopes, vibrato, bowed tremolo and rolls, 17
  timbre names, up to 48 voices, constant-power pan and a look-ahead
  limiter (0 samples clamped). `play -o` writes the frames to standard
  output. A 230 s, 16-part tune of 42 voices costs 9-10% of real time
  under TCG; the study `user/scores/orchestra` (17 parts, 45 voices) 6-9%. Old tune
  files read and sound as before. `tests/mpx3-orchestra`,
  `tools/orch-check` (Goertzel power per pitch per window).
- **The sound card (px30).** PAX plays sampled sound. `kernel/sound`
  drives QEMU's virtio sound device (`1af4:1059`, VIRTIO 1.2 §5.14) over
  px20's transport (which now keeps one transport record per device),
  INTx on the 8259: the control queue for `PCM_INFO`, `SET_PARAMS`,
  `PREPARE`, `START`, `STOP` and `RELEASE`, eight periods of 4096 bytes
  handed to the transmit queue and taken back as the device plays them.
  Programs see Linux's OSS interface, `/dev/dsp` (14:3, present only with
  the device): one opener (`EBUSY`), `write` that waits while every
  period is at the device (`EAGAIN` under `O_NONBLOCK`), SETFMT (U8,
  S16_LE; anything else answered S16_LE), CHANNELS 1-2, SPEED (the
  device's nearest rate), SYNC, RESET, GETOSPACE, GETODELAY, GETOPTR,
  GETBLKSIZE, GETFMTS, GETCAPS, OSS_GETVERSION; a close that plays out
  what is queued, as Linux's; a process that ends with the device open
  is silenced at once, its periods dropped and counted. Capture,
  `mmap`, `poll` and the mixer are refused or absent. Unmodified static
  Linux programs (`user/sound`: `dsptone`, `dspprobe`) play a tone in
  both channels and a ramp that comes back from QEMU's capture frame for
  frame; `/bin/play` gains a mixed mode (`-m`, the default when
  `/dev/dsp` opens): a tune's slots synthesised in integers at 48 kHz,
  square and triangle voices, an envelope, no clipping by construction,
  so a chord's pitches sound together (`tests/mpx3-sound`;
  `tools/wav-notes --pcm`, `--ramp`, `--gaps`, `--expect`;
  `tools/linux-sound` for the Linux side).
- **Readiness (px24).** A program may wait for more than one
  descriptor. `kernel/ready` answers `poll` and `epoll_create1`,
  `epoll_ctl` and `epoll_wait`: level-triggered, edge-triggered
  (`EPOLLET`) and one-shot registrations, `EPOLLRDHUP`, the errnos
  Linux gives for a duplicate, a missing entry, an object in itself
  and a regular file, a registration that lasts as long as its open
  file and is shared across `fork`; 16 epoll objects of 256
  registrations each, held in frames given back at the last close
  (`kernel/event`). `eventfd2` makes a counter a descriptor names.
  Readiness is computed at the wait: every kind of descriptor says
  which of POLLIN, POLLOUT, POLLERR, POLLHUP and POLLRDHUP hold (each
  rule the one Linux answered a probe), a call that finds nothing
  parks, and every change wakes every waiter to look again; a timeout
  is a deadline in the thread's own word, and a handled signal ends
  `poll` and `epoll_wait` with -EINTR. With them, the rest of what
  wolf's hosted runtime and lobo ask of Linux (both straced,
  `notes/px24/linux/`): `writev`, `sigaltstack` (a handler installed
  with SA_ONSTACK runs on the alternate stack), `sched_getaffinity`
  (one CPU), `getrandom`'s flags, `getsockopt(SO_ACCEPTCONN)`,
  -EALREADY for a second `connect` while one is under way, `F_SETFL`
  on the console's descriptors; a waiting stream send's progress and
  a wait's deadline are a thread's own, so two threads of a process
  may each wait. Bounds raised: 128 descriptors a process, 512 open
  files, 64 pipe buffers, 64 thread slots, 256 TCP control blocks, a
  listen queue of 128. A reset connection keeps the bytes it had
  received for its reader (measured on Linux; px23 threw them away).
  Refused by name: `EPOLLEXCLUSIVE`, `EPOLLWAKEUP`, an epoll object
  inside another, `EFD_SEMAPHORE`, `SS_AUTODISARM`. Not there, no
  strace having shown them: `ppoll`, `select`, `epoll_pwait`, `readv`,
  `sendmsg`, `recvmsg`, `timerfd`, `signalfd`. `tests/mpx4-ready`
  runs eight static Linux programs unmodified, byte-identical to
  Linux: five probes (`user/net/nbprobe.c`, `pollprobe.c`,
  `epollprobe.c`, `evprobe.c`, `restprobe.c`); `epollecho`, a server
  on `epoll` that holds 64 connections at once, is stormed twice —
  every connection made ready together, each answered once and none
  again without new bytes — and then serves 10,000 more with no
  registration, descriptor, control block or frame left behind; and
  `waitwolf`, a wolf server that serves twelve connections at once and
  a wolf client that waits, through wolf's hosted runtime (twelve, and
  six in one process, because wolf-lang#713 stalls a wolf program
  past about sixteen parked tasks on one CPU); over loopback, against
  `tools/net-peer --ready` and through QEMU's user-mode network with
  `tools/ready-host`, both tiers, BIOS and UEFI.

- **The writable tree (px27).** PAX's file tree is writable, in memory:
  `kernel/tree` keeps inodes (files whose bytes are frames under an
  index that grows with the file, with holes; directories of records)
  and the initramfs is its first contents, each file read in place from
  the archive until something writes to it. `openat` takes `O_CREAT`,
  `O_EXCL`, `O_TRUNC`, `O_APPEND`, `O_WRONLY`, `O_RDWR` and
  `O_NOFOLLOW`, with the mode and the process's `umask`; `write`,
  `pwrite64`, `ftruncate`, `truncate`, `mkdir`, `mkdirat`, `rmdir`,
  `unlink`, `unlinkat`, `rename`, `renameat`, `renameat2` (no flag),
  `fsync`, `fdatasync`, `access`, `faccessat`, `faccessat2` and `umask`
  answer; `copy_file_range` and `sendfile` copy between files, `splice`
  from a pipe into one; `statx`, `fstat` and `getdents64` answer from
  the inodes, with tmpfs's sizes and link counts for a directory and
  real times from the wall clock. A file unlinked while open lives
  until its last close; a directory removed under a process stays,
  empty, until the process leaves; `rename` is every check, then the
  change. Paths are resolved a directory at a time. The tree holds at
  most half the frames that were free at boot and never takes the
  machine's last 2,048: `ENOSPC`. Refused by name, each counted: hard
  and symbolic links, device nodes, changes of mode, owner and times,
  `O_DIRECT`, `O_SYNC`, `O_DSYNC`, `O_NOATIME`, `O_PATH`, `O_TMPFILE`,
  a `renameat2` flag, anything made or removed under `/dev`, and the
  `execve` of a program written since boot. The shell's image carries
  boreutils at bu21 (`abc59f5`), with `mkdir`, `rmdir`, `rm`, `mv` and
  `cp`; `tests/mpx3-tree` holds a static probe and a typed session to
  Linux's tmpfs byte for byte, the Linux side in a throwaway container.
  No disk: the tree is gone at halt. No link of either kind, no `chmod`,
  no `touch`, no `mmap` of a file, no AF_UNIX path socket, no `/proc`
  or `/sys` beyond `/proc/self/exe`.
- **Threads, futexes and signals (px26).** PAX's shell image runs the
  current pelt (sh05, `b32bebc`) and the current boreutils (bu20,
  `870815c`) unmodified. A process may have threads: `clone`/`clone3`
  with `CLONE_THREAD` makes one in the caller's group — the same
  address space, descriptors, working directory and signal actions; its
  own tid, stack, FS base, signal mask and x87/SSE/AVX state — `exit`
  ends a thread and `exit_group` the process, a thread's end zeroes its
  clear-child-tid word and wakes the futex there, and `execve` from a
  process with threads ends the others first. `kernel/futex` is wait
  and wake, with and without a bitset, private or not, with a timeout;
  every other operation is refused by name. `kernel/signal` delivers:
  `rt_sigaction` with handlers, `rt_sigprocmask` per thread,
  `rt_sigpending`, `kill`, `tgkill`, `tkill`, the frame a glibc
  handler expects on the thread's stack (siginfo, ucontext, the
  extended state as XSAVE wrote it) and `rt_sigreturn`, which puts
  back every register and that state; SA_RESTART, SA_SIGINFO,
  SA_NODEFER, SA_RESETHAND; the default actions terminate and ignore,
  with stop and continue refused by name; a signal ends a waiting
  `read`, `wait4`, `futex` or sleep with the call run again or -EINTR
  as Linux does each; SIGPIPE, SIGCHLD and a fault's signal reach
  handlers. The console's line discipline has ISIG: Ctrl-C, Ctrl-\
  and Ctrl-Z raise SIGINT, SIGQUIT and SIGTSTP for every process (PAX
  has one process group). Memory: a `PROT_NONE` mapping reserves
  addresses and takes no frame until `mprotect` gives it access (a
  thread's 128 MiB heap reservation costs 33 frames), and `madvise`
  honours MADV_DONTNEED and MADV_GUARD_INSTALL. For bu20's long
  listing: `readlink` and `readlinkat` answer `/proc/self/exe`,
  `sendfile` and `splice` copy to a pipe or the console,
  `copy_file_range` answers as Linux does where no file can be
  written, a file's blocks are whole pages, and CLOCK_REALTIME reads
  the CMOS clock (`kernel/rtc`), so a file from 1970 prints its year.
  `tests/mpx3-threads` runs one static glibc program
  (`user/elf/threads.c`) on Linux and on PAX and holds its 48 lines
  byte-identical — ids, every `futex` answer, handler order and
  siginfo, the frame's layout, 200 signals into a spinning thread
  whose handler overwrites every register, restarts and -EINTR, wait
  statuses, a fork and an `execve` from a second thread — and soaks
  10,000 threads and 12,000 signals with the kernel's counters flat.
  `tests/mpx3-shell` gains `shell-long` (`ls -l /bin`, `stat`,
  `readlink`, `env`) and `shell-sigs` over serial and the PS/2
  keyboard (`trap … INT` and Ctrl-C, Ctrl-C at an empty prompt, Ctrl-C
  on `sleep 30`, a pipeline whose reader ends first, `unset`, `exec`).
  Named limits: one CPU; no job control (no process groups, sessions
  or stopped processes); no `sigaltstack`, `rt_sigsuspend`,
  `rt_sigtimedwait`, timers, `rseq` or `set_robust_list` (glibc
  tolerates both last); real-time signals do not queue; the
  sigcontext's selectors
  are PAX's (0x23, 0x1b); sixteen slots hold every thread of every
  process.

- **TCP (px23).** An unmodified static Linux program listens,
  accepts, connects, reads, writes, shuts down and closes TCP
  connections on PAX, and so do two programs built by wolf.
  `kernel/tcp` is RFC 9293's state machine in 64 control blocks:
  active and passive open (and SYNs that cross), in-order delivery with
  up to four out-of-order intervals kept in the receive buffer,
  cumulative acknowledgements, a window that is never taken back and a
  zero window probed, the MSS option sent and honoured and every other
  option skipped by name, FIN each way and half-close, resets accepted
  only at RCV.NXT (elsewhere in the window they draw an ACK), RFC
  6298's retransmission timer with Karn's rule (floor 200 ms, not the
  RFC's 1 s), RFC 5681's slow start, congestion avoidance, fast
  retransmit and fast recovery, a bounded listen queue, 2 x MSL of 60 s
  in a table of 32,768 entries, initial sequence numbers per RFC 6528.
  A connection's buffers are 65,536 bytes each way in frames taken when
  it is established and given back when it ends. `kernel/socket` gains
  the stream forms of the socket calls and `listen`, `accept`,
  `accept4` and `shutdown`, each refusal's errno the one Linux gave the
  same program; a write to a connection that is over is `EPIPE` and
  SIGPIPE, as a pipe's. **Loopback is below IP now** (`kernel/ip`): a
  datagram of any protocol for the station's own address or 127/8
  waits on a queue of 64 frames and is delivered before the sending
  call returns, with no device needed; `kernel/udp`'s own loopback
  retired onto it, and the kernel pings itself at start-up.
  `tests/mpx4-tcp` runs ten witnesses three ways — against
  `tools/net-peer --tcp`, a TCP of the tools' own that injects loss,
  duplication, reordering, corruption and scripted single faults;
  against QEMU's user-mode network and its TCP; and with no device —
  each held byte for byte to the same binaries on Linux under the same
  script, with 16 MiB transfers each way, 10,000 connections each way
  and over loopback, and every captured segment judged by
  `tools/pcap-net`. Not here: `poll`, `epoll`, a thread for wolf's
  runtime to wait with, window scaling, SACK, timestamps, a delayed
  ACK, path MTU discovery, keep-alives.
- **UDP and the socket system calls (px22).** An unmodified static
  Linux program sends and receives UDP datagrams on PAX. `kernel/udp`
  judges a datagram's length and its pseudo-header checksum (zero
  means the sender made none; a wrong one is counted and dropped),
  hands it to the socket bound to its port, and answers one nobody
  takes with destination unreachable, code 3, through px21's limiter;
  it holds 16 sockets, each with a 65,536-byte receive queue in frames
  of its own, a port table with Linux's ephemeral range, and loopback:
  a datagram for the station's own address or 127/8 is handed to the
  receiving side in the sender's call and never touches the wire.
  `kernel/socket` is the calls — `socket`, `bind`, `connect`, `sendto`,
  `recvfrom`, `getsockname`, `getpeername`, `setsockopt`, `getsockopt`,
  and `read` and `write` on a socket — with each refusal's errno the
  one Linux gave the same program. A socket is an open file's node, so
  `dup`, `fork` and close-on-exec treat it as they treat a pipe's end,
  and the last close frees it. A receive with nothing queued parks the
  thread until a datagram or the socket's `SO_RCVTIMEO`.
  `tests/mpx4-udp` runs eight witnesses (`user/net/`) from the
  initramfs on a new kernel, `kmain_sockets`, two ways — against
  `tools/net-peer --udp`, which is the whole network and holds every
  frame to its bytes, and against QEMU's user-mode network with
  `tools/udp-host` at the host's end and QEMU's own DNS server — and
  holds each program's output and exit status to the same binary's on
  Linux, run by `tools/linux-net` in a network namespace addressed as
  PAX is with the same `net-peer` script on a tap device. Named
  limits: no TCP; no `poll`, `select` or `epoll`; no `sendmsg`,
  `recvmsg` or `shutdown`; one option set (`SO_RCVTIMEO`), two more
  read; no fragmentation (a datagram over 1472 bytes is `EMSGSIZE`)
  and no broadcast sends (`EACCES`); ICMP errors that arrive reach no
  socket; no loopback below UDP; no DHCP.

- **IP and ICMP (px21).** PAX answers ping. `kernel/ip` judges every
  received IPv4 header in one place — length, version, header length,
  the RFC 1071 checksum, total length against the frame, a time to
  live of 0, fragments, sources that name no single host, the option
  list, the destination — and counts each drop under its own name; it
  sends one datagram a frame, DF set, on-link or by way of the gateway
  from an address, netmask and gateway given at boot. `kernel/arp` is
  now a cache: eight entries that age out after a minute, a request
  repeated a second apart and given up after the third, two frames
  kept for each address still unresolved. `kernel/icmp` answers echo
  requests with the data intact, sends the kernel's own (`ping` on the
  kernel command line: six to the gateway, each round trip printed)
  and answers a protocol nothing speaks with destination unreachable,
  at most once a second. QEMU's user-mode gateway cannot send an echo
  request to a guest, so `tests/mpx4-net` gained a way to boot with a
  socket netdev whose other end is a script, `tools/net-peer`: it
  plays an on-link host, the gateway and a host behind it, sends echo
  requests that must be answered byte for byte, dozens of malformed
  and unwanted frames that must not be answered at all, and then
  10,000 more echoes.
  `tools/pcap-net` no longer knows a script: it judges every captured
  frame by a model written from the RFCs, recomputes every checksum,
  rebuilds every frame PAX sent and holds the kernel's counters to the
  capture's, one by one. Named limits: no fragmentation or reassembly
  (a 1500-byte MTU; a payload over 1480 bytes is refused), no UDP, TCP
  or sockets, one echo waited for at a time, IP options never sent, a
  source-routed datagram refused, the address a kernel's constant.

- **virtio-net (px20).** PAX sends and receives Ethernet frames. The
  kernel walks the PCI bus through configuration mechanism #1
  (`kernel/pci`; the census is printed with `pci` on the kernel
  command line), finds QEMU's virtio network device, transitional or
  1.x-only, and drives it through the virtio 1.x interface: the PCI
  capabilities' registers mapped in the device slot, the status
  handshake, two feature bits taken (VERSION_1 and MAC) and every
  other declined, two 64-entry split virtqueues with their parts
  aligned as the specification orders (`kernel/virtio`,
  `kernel/net`). The device interrupts on the 8259 line the firmware
  routed it to, level-triggered; the handler only reads the cause and
  wakes a kernel thread (`kernel/netd`), which hands each frame to its
  protocol. The kernel-internal frame interface is `net.send`,
  `net.rx_take`/`rx_give` and counters by cause; ARP (RFC 826,
  `kernel/arp`) is its witness: PAX, as 10.0.2.15, answers the
  gateway's request and resolves 10.0.2.2. `tests/mpx4-net` holds
  QEMU's capture of the whole exchange to the expected frames byte by
  byte (`tools/pcap-net`), runs 10,000 request-and-reply exchanges
  with the frame allocator's and the heap's books flat, sends 25,000
  frames in two bursts, and boots with no device and with a
  legacy-only one: each a named line and no panic. No IP, no sockets,
  nothing user-visible yet. Named limits: INTx only (no MSI-X), one
  buffer a frame (no merged buffers, no offloads), a four-entry ARP
  table with no ageing, the address a boot-time constant.

- **The screen (px19).** PAX draws its console on the framebuffer
  Limine hands it as well as on the serial port: the same bytes, a
  160×50 grid of Spleen 8×16 glyphs (BSD-2-Clause, vendored in `font/`)
  at QEMU's 1280×800, the common SGR colours (0 1 7 30–37 39 40–47 49
  90–97), deferred wrap, scrolling, a steady cursor, the boot replayed
  from the kernel's first line. The framebuffer is mapped
  write-combining through PAT entry 5 (uncached without the PAT).
  `TIOCGWINSZ` answers the grid when the screen is the console; a
  machine with no display device keeps 0 by 0. The shell's and the
  tour's kernels draw it and print nothing new. `tests/mpx3-screen`
  holds every headless screendump to `tools/screen-ref`'s picture of
  the same serial bytes, pixel for pixel, on both tiers, BIOS and
  UEFI; `tools/qemu-run --no-screen` boots with no display device.
  Named drift: no cursor movement or erase sequences (read and
  ignored), no back buffer (a scroll reads the framebuffer), no blink.

- **The speaker (px18).** PAX plays music through the PC speaker: the
  8254's channel 2 in square-wave mode gated through port 0x61
  (`kernel/speaker`), answering Linux's console ioctls KIOCSOUND and
  KDMKTONE (the interface a Linux beep program asks, measured by
  strace). `/bin/play` (`user/play`, wolf, one routine of assembly for
  the ioctl) plays plain-text note files (`title`, `tempo`, `gap`, a
  note and octave with a length, rests, dots and ties), checks a whole
  file before a sound and refuses a bad line by name, keeps an absolute
  schedule so no error accumulates, and lists `/usr/share/tunes` when
  called alone: `mambo` (Paxito, an original mambo-flavoured tune),
  `entertainer` (Joplin, 1902, public domain) and `scale`.
  `tests/mpx3-speaker` captures QEMU's speaker to a WAV file and holds
  every note of the scale within 1% of its pitch (measured: 0.25% at
  worst) and every onset of both tunes within 30 ms of its score
  (measured: 19 ms), from the kernel's own timeline read through the
  monitor. Named drift from Linux, on purpose: a tone stops when the
  process that started it ends, and every halt silences the speaker.
  Not yet: `/dev/tty0`, `/dev/console`, the evdev speaker.
- **wolf 0.2.27, a region across a switch, `/dev/tty0` and
  `/dev/console` (px21a).** pax builds with wolf 0.2.27 and lupin
  0.1.50, by archive digest; its three manifests that declare C list
  the `ffi` capability the release asks for. `kernel/sched` saves the
  freestanding runtime's ambient-region slot in the outgoing thread's
  record and restores the incoming thread's at every switch
  (`wolf_rt_ambient_get`/`_set`, through `kernel/heap`), so a kernel
  thread may hold a `region` open across a yield, a preemption or a
  wait and its allocations stay its own: `tests/mpx2-heap` H11 now
  asserts where the List lands, and H12 and H13 hold a region's bytes
  to a single-threaded control across preemptions and across a
  blocked `wait_all` and a sleep, with the heap's ledger at zero. The
  rule that remains: no allocation in an interrupt handler, and no
  region left open where a system call gives up its kernel stack.
  Every kernel now links `kernel/heap` and the runtime archive (the
  pair lives there). `/dev/tty0` and `/dev/console` open the console
  and answer its ioctls; Ubuntu's `beep`, built static from its
  source package by `tools/mkbeep` (the packaged binary is dynamic,
  and PAX has no loader for that yet), sounds 440 Hz and 880 Hz
  through them within 1% (`tests/mpx3-speaker` K7). wolf-lang#653 is
  still open at this pin; `kernel/net`'s literal stays.
- **Pipes, redirection and `cd` (px17).** pelt `3e7516c` (H2, wolf
  0.2.26) is the shell PAX boots, and its plumbing runs as on Linux:
  `ls /bin | wc -l`, `cat /etc/motd > /dev/null`, `cd /etc; cat motd`,
  a group reading one file through two children, `cd`'s errors — each
  typed session byte-identical to Linux's (`tests/mpx3-shell`,
  `shell-plumb`). New system calls: `pipe`, `pipe2`, `socketpair`,
  `sendto`, `recvfrom`, `fcntl`, `chdir`, `fchdir`; `getcwd` answers the
  real directory; `clone` without CLONE_VM is a **fork** (wolf 0.2.26's
  spawn forks, measured) on a copy of the caller's address space.
  Descriptors now share open files (one offset across `dup` and a
  child's copy, Linux's rule; px14's per-descriptor position is gone);
  pipes hold 65536 bytes, block, end at the last writer, and a write
  with no reader dies of SIGPIPE (status 13) under the default action
  (not pid 1) or answers -EPIPE; every process's end closes its
  descriptors. The tour's closing line now reads "All in wolf. Linux
  programs run on it unmodified: a shell, its pipes, its tools."
  Named drift: a seqpacket socket's record boundaries, a SIGPIPE
  handler not run, CLONE_CHILD_CLEARTID not kept, a fork copies every
  page.
