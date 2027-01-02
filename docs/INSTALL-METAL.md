# Installing PAX on the CachyOS host

This is the runbook for installing PAX from the USB stick onto a SATA SSD in the CachyOS host, after the first boot (px77) has
shown that the stick boots and the keyboard works. Every step below was rehearsed in QEMU on a machine shaped like
the CachyOS host (`tests/mpx6-kasumi`: OVMF, no serial port, the stick and the keyboard on one xHCI controller, an NVMe disk
standing in for CachyOS, three SATA disks on the AHCI controller). The reference screens it took are in
`notes/px78/screens/`; each step names the one to compare against.

## What the installer will and will not write

The installer writes to one disk only: a disk whose model and serial match a line in `/pax/install-targets` on the
stick. The stick ships with that file naming no disk, so until you add a line, the installer writes nothing anywhere.
Every other disk is listed with its model and serial and refused by name. Four refusals come before the list is even
read: the disk `/` is on, a mounted disk, a read-only disk, and the stick itself (any disk whose first partition holds
`/boot/initramfs.cpio`, which is how the installer recognises a PAX live medium).

The graphical installer has one more way. While the file names no disk, it lets a person confirm a disk that they chose, read
the review of and were asked about again by name; it then passes that on as `--person-agreed`
([the review list](INSTALL-REVIEW.md#a-disk-that-no-list-names)). As soon as the file names a disk, it binds the graphical
installer as well, so on a machine with a second system in use the line below is still the safest way. `pax-install` itself,
guided or scripted, always needs the line. The four refusals above hold in every case.

The CachyOS host's own disks are never to appear in the file:

| disk | what it is | rule |
|---|---|---|
| `nvme0n1` | Samsung 990 PRO, the CachyOS root | never on the list |
| `sda` | Samsung 870 EVO 4TB, `/mnt/steamlib` | never on the list |
| `sdb` | SanDisk 512G | never on the list |
| the new SSD | the install target you plug in | the only line in the file |

Under PAX the disk names can differ from CachyOS's (PAX names SATA disks in port order, then USB disks). The model and
serial are what the list matches, never the name.

The target may hold anything: an older install's partitions and file systems are fine, and all of it is erased. After
writing the new partition table and before anything else, the installer zeroes the old disk's bytes where they would
still be read: all of the BIOS boot partition (partition 3, bytes 1 MiB to 2 MiB), the first and last MiB of the EFI
partition and of the root, the first MiB outside the partition table and the phase log, and the few sectors before
the backup table. The install log names these phases `zero-bios`, `zero-esp`, `zero-root` and `zero-gap`. (Before
px86 nothing cleared partition 3, and on the CachyOS host's 860, whose old first partition began at sector 2048, Limine found
the old file system there and refused; see the end of this page.)

## What you need

- The stick, written from the PAX image with balenaEtcher (or `tools/usb-write`), as for px77.
- The target SATA SSD, plugged into a free SATA port on the board.
- A phone camera. There is no serial port: the photos and the log the installer writes to the stick are the record.

## 1. Read the target's model and serial in CachyOS

Plug in the target SSD and boot CachyOS as usual. Find the new disk; it is the one that is not `nvme0n1`, `sda` or
`sdb`:

```sh
lsblk -o NAME,SIZE,TRAN,MODEL,SERIAL
```

Then read its identity exactly as the installer will compare it (replace `sdc` with the new disk's name):

```sh
cat /sys/block/sdc/device/model /sys/block/sdc/device/serial
```

Linux shows a SATA disk's model as the SCSI product field, at most 16 characters, so a "Samsung SSD 870 EVO 500GB"
reads `Samsung SSD 870` here. PAX shows the same 16 characters on purpose, so copy what `cat` prints, not what `lsblk`
or the label on the drive says. Trailing spaces do not matter; the installer trims both values.

## 2. Write the line on the stick

Plug the stick in under CachyOS and find it (`TRAN` is `usb` in the `lsblk` above; call it `sdX`). Its first
partition is a FAT32 EFI system partition that any OS can write. Append one line, then read the file back. The
commands are bash's; from fish, run `bash` first. Replace `sdX` with the stick and `sdc` with the target:

```sh
sudo mount /dev/sdX1 /mnt
d=sdc
printf 'model=%s serial=%s\n' "$(sed 's/ *$//' /sys/block/$d/device/model)" "$(sed 's/ *$//' /sys/block/$d/device/serial)" \
    | sudo tee -a /mnt/pax/install-targets
cat /mnt/pax/install-targets
sudo umount /mnt
```

The file's last line should read like `model=Samsung SSD 870 serial=S6PXNM0T612345A`. Lines starting with `#` are
comments. A line that is not exactly `model=… serial=…` makes the installer refuse every disk and name the line, so
nothing is written by mistake. Leave `/pax/logs/` alone: the installer writes its logs there.

### From macOS (px77c)

macOS never mounts an EFI system partition by itself (after flashing, Finder shows nothing; if macOS calls the disk
unreadable, choose Ignore, never Initialize). Mount it by hand; no `sudo` is needed. `diskutil list external` names
the stick as the disk whose partition 1 reads `EFI PAX-ESP`:

```sh
diskutil mount diskNs1
echo 'model=Samsung SSD 870 serial=S6PXNM0T612345A' >> /Volumes/PAX-ESP/pax/install-targets
grep '^model=' /Volumes/PAX-ESP/pax/install-targets
diskutil eject /Volumes/PAX-ESP
```

The `grep` must print one line, yours. macOS leaves `.fseventsd/` and `pax/._install-targets` on the stick; PAX
ignores both (px77c's leg B installed from a copy written this way, its ESP `fsck.fat -n` clean).

### Without CachyOS: the line from an inventory (px77c)

Linux is not the only place to read the line. The install stick's own `pax-install --inventory`, booted with its list
still empty (it writes nothing then), prints under each disk the indented line `model=… serial=…`: that is the line,
in this spelling. An older stick (101e7761, before R-px78-5) prints the whole ATA model instead; its line becomes this
one by keeping the model's first 16 characters (spaces count, case unchanged) and dropping the spaces at the end of
those 16, with the serial copied whole. Measured on one QEMU disk under both sticks and Linux 7.2.4: `Samsung SSD 870
EVO 500GB` becomes `Samsung SSD 870`; `WDC WDS500G2B0A-00SM50` becomes `WDC WDS500G2B0A-`; `CT500MX500SSD1` stays.

## 3. The firmware settings

The CachyOS host is an ASUS ROG Maximus XIII Extreme. Press Delete at power-on for setup and F8 for the one-time boot menu (the
board manual's keys; the splash screen names them too).

**SATA mode: AHCI.** The CachyOS host's SATA controller already runs in AHCI mode (CachyOS sees it as `[8086:43d2]`, a SATA
controller, class 01.06), so nothing needs changing. In setup it is under Advanced, PCH Storage Configuration, SATA
Mode Selection. If someone has set it to Intel RST, PAX attaches no SATA disk and prints, early in the boot text:

```text
AHCI: Intel RST/RAID mode at 00:17.0: switch the firmware to AHCI
```

In that case set it back to AHCI. CachyOS itself needs AHCI to see `sda` and `sdb`.

**Secure Boot.** px76's notes record nothing about Secure Boot on the CachyOS host, and nothing in PAX is signed for it: the
pinned Limine EFI program on the stick is not a Secure Boot signing or key-enrolment solution (`docs/BOOT.md`). If the
firmware enforces Secure Boot, it refuses the stick, usually by skipping it in the boot menu or showing a security
violation. If px77's first boot already worked, leave the setting as it was. If not, turn enforcement off (on ASUS
boards: Boot, Secure Boot, OS Type: Other OS). If CachyOS unlocks an encrypted disk through the TPM, changing Secure
Boot changes what the TPM measures, and CachyOS will ask for the passphrase or recovery key on its next boot: have it
to hand.

**Boot order.** Change nothing. PAX writes no firmware boot entries; the stick and the installed disk both boot by
the removable-media path `\EFI\BOOT\BOOTX64.EFI`, which the firmware offers from its boot menu.

## 4. Boot the stick and check the list

With the target SSD and the stick both plugged in, power on, press F8, and pick the stick's UEFI entry. Limine shows
its menu (px77a's `01-limine-menu.png`); let the default boot. At `login:` type `root` (the live medium has no
password). Then:

```sh
pax-install --check
```

Compare with `02-check.png`. You should see:

- `Install log: not written: --check writes nothing`;
- `Disks (N); install allow-list /dev/sdX1:/pax/install-targets, 1 line(s)`;
- `nvme0n1`, and each SATA disk that is not the target, with its `model=… serial=…` and
  `refused: not on the install allow-list: …`, followed by the line that would allow it (never add it);
- the target with `on the install allow-list`;
- the stick with `refused: a PAX live medium (the boot stick, or a copy of it)`.

**Photo 1: this screen.** If the target is refused, stop here: its refusal prints the exact line that would allow it,
so compare that with the file on the stick (step 2). If `nvme0n1`, `sda` or `sdb` is anything but refused, stop and
power off (`poweroff`; `reboot -p` is the same); do not install.

## 5. Install

Run the guided installer:

```sh
pax-install
```

1. The target page (`03-target-page.png`) numbers every disk and marks the refused ones; only the target can be
   chosen. Type its number and Enter.
2. Type a user name (uid 1000; the installer makes it a member of group `sudo`, gid 27, as Ubuntu's does).
3. Type a system hostname, or press Enter to use `pax`. Use 1–64 ASCII letters, digits, hyphens or dots; each label starts and ends with a letter or digit.
4. Answer `y` or `n` for the games.
5. The plan appears (`04-plan.png`): the target, its size, the partitions and the seed, then one summary naming the
   disk, for example:

   ```text
   Erase Samsung SSD 870, serial PX78-TARGET-0001 (500.1 GB, /dev/sdc), and install PAX?
   The root file system is ext3 (default), journalled (data=ordered).
   Type yes to install; anything else cancels: pax-install>
   ```

   There is no file system question. The default is ext3 (`--ext3`). Only
   `--ext2-preview` or `--ext4-preview` selects a preview, labelled as such
   in this summary. The ext2 preview has no journal. Upgrading an installed
   system never changes its file system or replaces `/etc/hostname`. An older install without that file keeps it absent and boots as `pax`.

   **Photo 2: the plan and the summary, before typing anything else.** Check that the model and serial are the
   target's (the size is in decimal GB or TB, as on the disk's label).
6. Type `yes` (lowercase) and Enter. Anything else (`y`, `YES`, `q`, an empty line) cancels with nothing written;
   run `pax-install` again.
7. `Set a password for root now?` and then the same for your user: `y` runs `passwd` for that account (type the
   password twice; it is never echoed and never written to the log), `n` leaves the account locked. Either answer is
   fine: with no password for root or your user, root logs in at the console with no password until one is set.

**If power fails during installation, start again from the install medium.** None of these formats can
resume a partial install. On an ext4 preview install, PAX can grow the directories it creates. It may return
`ENOSPC` for a directory Linux created with extents when a new entry needs another directory block.

The installer stages the live system, then writes the partition table, zeroes the old disk's bytes where PAX's
partitions go (`zero-bios`, `zero-esp`, `zero-root`, `zero-gap`: about 6 MiB in all), then writes the EFI
partition, the root and Limine, saying `durable` after each phase. In the QEMU rehearsal onto a 500 GB disk it took
24 s from the confirmation under KVM and 161 s under full emulation (the root's 7.8 GB of inode tables are written in
full); a real SSD over SATA should be nearer the first. When it says `Installation complete` (`05-complete.png`), **photo 3**, then type `poweroff`.

## 6. The install log

The installer writes its full transcript to the stick as it goes, flushed after every step: the inventory, every
refusal, the plan, each phase's verdict, and the SHA-256 of the first MiB of each partition it wrote. It is on the
stick's EFI partition as `/pax/logs/install-1.txt` (the next install writes `install-2.txt`). From CachyOS:

```sh
sudo mount /dev/sdX1 /mnt && cat /mnt/pax/logs/install-*.txt; sudo umount /mnt
```

Copy the file off for the lane that reads the result. If the screen ever said `install log: stopped: …`, the install
carried on without the log; the photos are then the record. The target also keeps its own short phase log in its
first MiB (bytes 65536 to 131071), which survives even if the stick is lost.

## 7. Boot the installed disk

Remove the stick. Power on, press F8, and pick the target SSD's UEFI entry (the firmware lists it by its model). PAX
boots from the disk with no boot entry of its own: the firmware makes the menu's option for the device and loads
`\EFI\BOOT\BOOTX64.EFI` from its EFI partition. Choose it from the menu rather than waiting: in the QEMU
rehearsal, with the stick gone and nothing chosen, the firmware went to its UEFI shell instead of trying the disk.
The login prompt reads (`06-disk-login.png`):

```text
pax login:
```

**Photo 4: this screen.** If you gave your user a password (step 5's last question), log in as that user and run
`sudo id`: it asks for your password, then prints `uid=0(root) ...`. If you gave neither root nor your user one, log
in as `root`: the console says

```text
PAX: no password is set for root or for group sudo, so root logs in without one; set one with passwd.
```

and lets root in. Run `passwd NAME` with your user's name, `exit`, and log in as that user: `sudo` asks for your
password. Run `ls /home` and `cat /etc/pax-release`.
To check the safety rule from the installed system, `pax-install --check` refuses its own disk as `the running root`.
Power off with `poweroff` (px87: the reboot program under its second name; `reboot -p` is the same).

## 8. Back to CachyOS

Power on, press F8, and pick CachyOS's entry on the Samsung 990 PRO (it is where it always was: PAX never writes
`nvme0n1`, `sda` or `sdb`, and writes no firmware variables). If the firmware has put the new SSD first in its boot
order by itself, set Boot Option #1 back to CachyOS in setup (Boot, Boot Option Priorities), or unplug the SSD.

## If something goes wrong

- The boot stops before `login:`: photograph the last screen, power off, boot CachyOS, and send the photo.
- The installer stops with `pax-install: stopped: …` or `pax-install: staging …`: photograph the screen, then read
  the stick's log (step 6). Nothing is rolled back; the target may be partly written, and that is harmless to every
  other disk. Running the installer again on the same target starts over.
- The installed disk does not boot: photograph the screen, then boot the stick again and run `pax-install --check`;
  the target should now show `PAX's install layout`.
- The install stops at the `limine` phase with Limine's own text:

  ```text
  error: The partition selected to install the BIOS boot code to contains
         a recognised filesystem.
         Pass `--force` to override these checks.
         **ONLY DO THIS AT YOUR OWN RISK, DATA LOSS MAY OCCUR!**
  Install failed, undoing work...
  ```

  That is a stick from before px86 (197330ad and older) on a used disk: nothing cleared partition 3, and the old
  disk's first file system began there. A stick from px86 on zeroes it first (`phase zero-bios: durable` in the log),
  so the message cannot come from the old disk. `pax-install` has no `--force`, and Limine's is never the answer: its
  other checks stay on. Write a px86 stick (or later) and install again; the partly written target is simply erased
  again.
