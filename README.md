# PAX

A Linux-compatible operating system written in wolf: a kernel that runs Linux's x86-64 userspace unmodified, and a
userspace built in wolf.

PAX is a clean-room implementation of Linux's userspace ABI. It contains, translates and derives from no Linux kernel
source; `docs/SOURCES.md` lists what each part was written from. Every behaviour claim
below is a scripted QEMU test that CI runs, and where the behaviour is Linux's, the test holds PAX byte for byte to a
real Linux booted the same way.

Licence: GPL-3.0, with the wolf Training Data Permission (`LICENSE-TRAINING-DATA`).

## At a glance

| Area | What PAX does today | Held to |
|---|---|---|
| Boot | Limine 12.11.2 from one hybrid ISO (BIOS and UEFI), from a GPT disk, or from a live USB stick; a guided installer onto the one disk the stick's allow-list names, its log written to the stick | both firmwares under QEMU, every push; the whole install on a machine shaped like the CachyOS host |
| Programs | Static x86-64 ELF run in ring 3 with Linux's syscall numbers (a dynamic program, one with a `PT_INTERP` or a PIE, refused by name with its interpreter named); `fork` (glibc's and wolf's `clone`, and musl's `fork` itself), `vfork`, `posix_spawn`, `execve` with Linux's argument limits (a quarter of the stack: 262,144 bytes), `#!` lines, threads (`clone3`, `futex`), signals with the full frame restored, job control and sessions; `getrusage` (user and system time, the peak resident set, the context switches, a process's and its children's); `ptrace` (TRACEME, ATTACH, SEIZE, stops and events, registers, memory, single-step, hardware watchpoints), the requests a debugger uses; a fixed 1 MiB initial stack | the same binaries on Linux, byte for byte |
| Users | `root`, `pax` and the service account `lobo`; real, effective, saved and file-system ids; every path walk, mode, owner and signal checked by Linux's rules; set-user-ID and set-group-ID honoured as `execve(2)` says (`no_new_privs`, `nosuid`); `login`, `su`, `sudo` and `passwd` in wolf; passwords in `/etc/shadow` as scrypt `$7$`, none in any image | Linux as root and as a user; Ubuntu's `login`, `su`, `sudo` and `passwd` for the commands |
| Files | A writable in-memory tree seeded from the initramfs: links, modes, times, holes, `rename`; `mmap` private and shared, `mremap`, FIFOs, `flock`; `/dev`, `/proc`, `/sys`, `/tmp` | Linux's tmpfs in a throwaway container |
| Disks | Up to eight disks: virtio (four), NVMe (`nvme0n1`, major 259), SATA AHCI (`sda`, major 8, LBA48; a controller in RAID mode named and left alone), or USB mass storage (`sdX`, Bulk-Only Transport), with GPT or MBR tables and `/dev` nodes; ext2 read and written, file data past 2 TiB on every bus; ext3's journal written and replayed; `/` on the disk, `mount(2)`, `/etc/fstab`, `mount` and `umount`; an offline `fsck.ext2` in wolf | Linux 7.3.0 under QEMU (NVMe and AHCI: 7.2.4) and e2fsprogs |
| Network | virtio-net, and Intel's 82576 (by MSI-X) and I225/I226 (polled) on one ring model; ARP, IPv4, ICMP, UDP, TCP (RFC 9293, 6298, 5681), Unix sockets, `poll`, `epoll`, `eventfd`; 256 TCP connections; a DHCP client (RFC 2131) when `/etc/pax-net` says `dhcp`, with `/etc/resolv.conf` from the lease, or a static address when it says `static`; the console every image boots takes its address so, bounded: a missing device, a cable with no link or a server that never answers never stops the boot; names resolve through the C library's resolver as on Linux (`/etc/hosts`, then DNS) | Linux in a namespace, captures rebuilt byte by byte, and dnsmasq as a black box for every lease event |
| Console | A 16550 serial console when present, PS/2 and USB keyboards over xHCI with MSI or INTx, one line discipline with Linux's termios and termios2 ioctls on the console and pseudo-terminals; USB mice and tablets, their events in `/dev/mouse0`, a pointer on the screen and xterm's SGR mouse reports for the program that asks; a firmware-sized framebuffer with the Linux VT's colours and 690 glyphs | typed sessions on a Linux pseudo-terminal; screendumps against a reference renderer |
| Firmware | Checksummed ACPI tables, one boot line each; a local APIC tick calibrated against the HPET (checked against the ACPI PM timer), else the PM timer, else the PIT; the xHCI on MSI where it offers it; ACPI reset and static S5 power-off; every boot line on the screen with no serial port | QEMU BIOS and UEFI, including machines with no HPET, no PIT, no COM1, a 3840×2160 GOP and BARs above 4 GiB |
| Sound | The PC speaker through Linux's console ioctls; virtio sound behind OSS `/dev/dsp`; `/bin/play`, an orchestra of 17 timbres | QEMU's capture, every pitch within 1% |
| Shipped programs | init (an installed system's PID 1), pelt (the shell; PID 1 of the dev and release images and the stick), boreutils (107 utilities), scent as `grep`, den as `git`, burrow as `ssh` and its server `burrowd`, yew, sniff (the debugger), lope, aspen, lupin, lobo, clef, three wolf games | the same binaries in a Linux container |

What PAX is not: a security boundary. The permission checks hold for honest programs; the kernel has never been fuzzed
or audited, it loads programs at fixed addresses, the live USB entry accepts `root` with no password, and so does an
installed console until its owner sets a password.


## Passwords, `login`, `su` and `sudo`

PAX honours the set-user-ID and set-group-ID bits of a program as Linux does
(`execve(2)`: the file's owner becomes the effective user id; a set-group-ID
file needs group execute; a script's own bits are ignored; a `nosuid` mount
and `no_new_privs` switch them off). Four programs, written in wolf, keep the
accounts, and all four read one password file:

- **`/etc/shadow`**, root's, mode 0600 (Ubuntu's is 0640 with a `shadow`
  group, read by helpers PAX does not have; every reader here is root). One
  line an account, locked by default (`!`, or `*` for root). A password is
  stored as scrypt in crypt(5)'s `$7$` form (N = 2^17, r = 8, p = 1: 128 MiB
  and about 0.6-0.7 s a check on PAX on a laptop i7 under KVM), the
  string Ubuntu's own crypt reads, made with a fresh 16-byte salt from the
  kernel's random source (RDRAND: a machine without it cannot set a password). `/etc/passwd`'s second field stays `x`.
- **`passwd`** (`user/passwd`, set-user-ID root) sets a password: root
  anyone's, a user only their own after the current one. `passwd -S` shows the
  state (`L`, `NP` or `P`), and root can lock (`-l`), unlock (`-u`) or empty
  (`-d`) an account.
- **`login`** (`user/login`) is an installed system's console: `pax login: `,
  then `Password: ` with no echo. A failure waits 3 seconds and says `Login
  incorrect`, the same words for a wrong password, a locked account and one
  that does not exist; five failures end the try, and 60 seconds end an
  unfinished one. Then `/bin/init` starts it again, as it does after every
  logout (below).
- **`su`** (set-user-ID root) asks for the target's password, once. A wrong
  one waits 3 seconds and says `su: Authentication failure`. Root is never
  asked.
- **`sudo`** (set-user-ID root) asks for **your** password for a rule that
  does not say `NOPASSWD:`: `[sudo] password for NAME: `, three tries, 2
  seconds after each wrong one. It asks before it refuses, too, as Linux's
  does. A right password is remembered for 5 minutes on that terminal (`sudo
  -v` renews it, `sudo -k` forgets it, `sudo -K` removes the record; a reboot
  forgets it). `-S` reads the password from standard input, and `-n` refuses
  rather than ask.

**When memory has run out, root still gets in.** The last 8 MiB are root's.
When a request of root's needs more than is left, the ordinary program that
holds the most memory is ended, at once, and its terminal says `NAME (pid N)
was ended: the system's memory ran out and root needed it.` A password check
takes 128 MiB, so a login, a connection to the ssh service, or any user's `su`
or `sudo` can set this off; for `su` and `sudo` that user's own programs go
first. Programs of root's are never ended for it. There is no way yet to mark
another program as one to keep. One gap is left: with 24 to 60 MiB free an ssh
login by key can still fail, because the part of it that runs as you is refused
and nothing of root's is; the console is not affected.

**No image ships a password.** The live USB and the dev and release images
have no `/etc/shadow`, so every account is locked. The dev and release images
boot to a root shell, as they always have, and the live USB's entry still lets
`root` in with no password. **An installed system lets `root` in at the
console with no password, and says so, while no account that can reach root
has one** (root itself and every member of group `sudo`): `PAX: no password is
set for root or for group sudo, so root logs in without one; set one with
passwd.` An unconfigured system is exactly as open as an installed PAX was
before passwords, until its owner sets one. A password for root or for a member
of `sudo` closes that door: from the next login on, root needs its own
password, or stays out if it is locked. A password for any other account
(`lobo`'s, say) leaves it open, so the console never ends with no way to root.

**Installing and upgrading.** The guided `pax-install` asks, after the
confirmation and before it writes anything, `Set a password for root now?` and
the same for the new account. Each `y` runs `passwd` for that account (the
password goes to the new system's `/etc/shadow` and never to the install
log), and each `n` leaves it locked. The scripted install leaves both locked.
Either way the new account is made a member of group `sudo` (gid 27), as
Ubuntu's installer makes its first user. **An upgrade never touches
`/etc/shadow`.** An install made before passwords has none, and its upgrade
makes one with every account locked. An upgrade also makes the installer's
account (uid 1000, by `/etc/passwd`) a member of `sudo` in `/etc/group`: it
appends `sudo:x:27:NAME` when there is no `sudo` line, adds the name when the
line lacks it, and changes nothing when it is already there; every other line
stays byte for byte. An `/etc/group` that gives gid 27 to a group not named
`sudo`, or has `sudo` at another gid, refuses the upgrade by name without
changing any file: that file is yours to fix. Before confirmation, the
upgrade plan names components and paths the new image drops and any change
between development and release images; a missing kind on an older image
is reported as unknown. The stick can still apply such a plan after you
confirm it. If the EFI partition is too full for the planned writes, the
upgrade stops before confirmation and names the disk, bytes needed and bytes free.
No installed file is changed and nothing is written to the EFI partition.
Mount and journal bookkeeping can still change; on mounts that track access
times, reading may update them.
On the 860, that means: boot
the new stick's upgrade entry, run `pax-install --upgrade`, type the line it
prints, and power off. Boot the disk and log in as `root` with no password (the
console says why). Run `passwd NAME` with your account's name, then log in as
that account: `sudo` asks for your password. From then on root's door is shut,
and root at the console needs a password of its own (`sudo passwd root` sets
one).

**`sudo`'s policy.** The image ships `user/sudo/sudoers`, two of Ubuntu's rules:

    root ALL=(ALL:ALL) ALL
    %sudo ALL=(ALL:ALL) ALL

The second lets **every member of group `sudo`** (gid 27) run anything as
anyone after their own password, as on Ubuntu. The installer's account is one,
and another administrator is made one the same way, by adding their name to
`/etc/group`'s `sudo` line. Ubuntu's third rule, for a group `admin`, is left
out: PAX has never had one. The service account `lobo` (990) has no rule.
`sudo -i` gives a root shell,
`sudo -u lobo CMD` runs as another user, and `sudo -l` shows what you may run.
Every use, allowed or refused, appends a line to `/var/log/sudo.log` (root's,
mode 0600; sudo's format, `Mon DD HH:MM:SS : user : ...`, with the time in
**UTC**, since PAX keeps no zone, and the failures `3 incorrect password
attempts`). A rule's command matches by an equal path or by naming the same
real file (a symbolic link is fine); a relative path, `..` or `//` in a rule
is refused by name. `sudo` reads `/etc/sudoers` and files in `/etc/sudoers.d`
only when they are root's and not group- or world-writable, as Linux's `sudo`
does. The subset it implements, and what it refuses by name, are in
`user/sudo/sudo.lu`'s header.

`tests/mpx5-sudo` holds all of it to Ubuntu 24.04's own `login`, `su`, `sudo`
and `passwd`. Sessions typed at PAX's console are compared with the same keys
typed at PAX's programs and at Ubuntu's in a container. The rows where PAX
differs on purpose are named in `notes/px106/named.txt` and
`notes/px103/ctnamed.txt`.

All of this is **enforced for honest programs; not a boundary against an
attacker**: the kernel has never been fuzzed or audited and loads programs at
fixed addresses.

## Logging out: pid 1 on an installed system

An installed PAX's pid 1 is `/bin/init` (`user/init`, in wolf). Its `/etc/pax-run` names `/bin/login`, as every
installer has written it, and login, run as pid 1, execs `/bin/init`. Before reading accounts or starting
services, init checks for package state. On a managed root it waits for package recovery to finish. A failure
opens a restricted rescue console instead of a login. An explicit maintenance boot requires a configured
root password and starts no normal services. [Package recovery at boot](docs/BOOT.md#package-recovery-at-boot)
describes the handoff. This gate alone does not enable package writes: the image still carries a client
that refuses the running root, and does not yet ship the reserved recovery copy.

On an ordinary successful boot init does the following once:

- `/run`: a fresh tmpfs, 0755, so it is empty at every boot (`/` itself is on the disk); `/run/user` 0755, root's;
  and `/run/user/UID`, 0700, the account's own, for every account whose shell is not a `…/false` or `…/nologin`;
- what the boot's first program did before: sudo's records emptied, `pax-boot-status record`, utmp emptied and the
  boot's record in utmp and wtmp (`last` shows it as `reboot   system boot`), the hooks of `/etc/pax-boot.d`
  (burrowd's and logd's among them) in a process group each;
- then it gives the console up and, for as long as the machine runs, starts `/bin/login` on it in a session of its
  own (`HOST login:`), waits, and starts it again.

**alpha in the hooks' place.** The word `pax.services=alpha` on the kernel command line, or `/etc/pax-services`
holding the one word `alpha`, has init start alpha, the service manager, before the hooks: `/bin/alpha manager --kmsg`,
a job in pid 1's session that never takes the console, its lines in the kernel's log. The command line's word wins
over the file, and `pax.services=hooks` is the way back for one boot. With neither, or with a word that is neither
`alpha` nor `hooks` (init says so), the boot is the hooks', as before. Under alpha a hook of `/etc/pax-boot.d` still
runs unless a unit has its name (`/usr/lib/alpha/units/NAME.unit` or `/etc/alpha/units/NAME.unit`). When alpha ends,
init says so in one line and starts it again a second later, doubling to a minute while it keeps ending at once. When
there is no `/bin/alpha`, or its first run refuses to start (status 1 or 2), every hook runs.

**The units the images ship** (`user/units`, in `/usr/lib/alpha/units`) do what the hooks `burrowd` and `logd` do.
`burrowd-key` makes the host key when there is none and shows its fingerprint; `burrowd` starts only once that is
done. burrowd and logd are started again however often they end, a second later and doubling to five minutes.
`alpha status` shows them to anyone; `sudo alpha restart burrowd` leaves the ssh
sessions that are open alone. If alpha itself is killed, init starts it again and the services go on, but the new
alpha shows them as `failed` and does not watch them: it starts one again only once the old one has ended. `pax-upgrade` and `pax-boot`
stay hooks: both write the EFI partition and they share no lock, so init runs them one after the other. A build of
the images has the image's own alpha read the units, and stops on an error or a warning (`tools/check-image-units`).

These run once a boot whatever happens at the console: `exec /bin/login` in a shell logs in again in that session
but runs no hook a second time, restarts no service, keeps sudo's records and writes no second boot record (login
is not pid 1 then). And while it waits, init reaps every process the kernel hands it, as Linux's pid 1 does: a
program whose parent ended before it does not stay a zombie under pid 1 once it ends, logged out or not.

**`exit`, `logout` or Ctrl-D at an empty prompt** ends the login shell, and so the session: `HOST login:` comes
back at once (2 seconds later when something in the session ignores SIGHUP), and the machine keeps running. What
the session left behind is hung up, as logind ends a session's processes: every process still in it gets SIGHUP (and SIGCONT, so a stopped job hears it), and one
still there 2 seconds later gets SIGKILL, which init says in one line (`init: the session of pid N: SIGKILL to 1 of 2
…`). A process that left the session first, with `setsid` as a server does, is not touched: it goes on, init's child
once its parent has ended, and init reaps it when it ends. What the boot hooks started (burrowd) is in pid 1's own
session and never hung up, and an ssh session open across a console logout goes on. The console's terminal modes are
put back as the boot left them (a program that left it raw or with echo off does not reach the next login), and the
console is root's 0600 again until the next login gives it to its account. sudo's remembered password does not
reach the next session: its record names the session's leader, a new process at every login. The logout is in the
login records at its own time: init marks the session's utmp entry ended and appends that to wtmp, as utmp(5) has
init do, so `last` shows the session ended at the logout (`last -e`: `logout`, or `signal N` when a signal ended
the shell), not at the next login.

**The runtime directory.** login sets `XDG_RUNTIME_DIR=/run/user/UID` (the XDG Base Directory Specification's),
making the directory when it is not there (an account added since the boot). It is where a per-user server puts its
socket: it is the account's alone, and empty after every boot. Over ssh the directory is there but the variable is
not set (burrowd sets the same variables for every account).

**Shutting down** is as before: `sudo poweroff`, `sudo reboot`, or `sudo reboot -h` to halt. The kernel ends every
process, init too (SIGTERM and SIGCONT, then SIGKILL after 2 seconds), writes the volumes and resets, halts or
powers off.

**Where pid 1 is not init.** The dev and release images boot to a root shell, pid 1
`/bin/env ENV=/etc/shrc /bin/sh -i -m` (pelt), and the live stick to its live login script (pelt): on both, `exit`
ends pid 1, writes `/` and halts, as it always has, and there is no `/run` tmpfs or runtime directory.
`tests/mpx5-init` holds all of it at the console of an installed-shaped image, and `tests/mpx5-burrowd` the ssh side.

**Your own shell file.** The last thing `/etc/shrc` does is run `~/.config/pelt/shrc`, when that is a readable
regular file. It runs wherever `/etc/shrc` runs, as the account whose `HOME` it is: a console login, a terminal over
ssh, and a shell from `su USER` (su sets `HOME` to the target's). A command over ssh and `sudo -s` read no `ENV`, so
they do not run it. PAX ships no such file; write one to set your own variables, aliases or a program to start at
login (`exec` in it replaces the login shell, as at a prompt). A failing command in it leaves the prompt working; an
`exit` in it ends the session, and on an installed system init asks `login:` again. Where pid 1 is the shell (the dev
and release images), an `exit` in the file ends pid 1 and halts the machine, as `exit` typed there does. The path is
one line in `user/shrc`. `tests/mpx5-init` (I17 to I21) and `tests/mpx5-burrowd` (B44, B45) hold all of this.

## Quick start

On a Linux x86-64 host with binutils, cc, make, curl, xorriso and `qemu-system-x86_64` (the Hosts table below says what
each machine can do):

```sh
tools/fetch-limine                          # Limine 12.11.2 by digest, into .pax-cache/
tests/proof                                 # the harness's own proof: build the stub, boot it under BIOS and UEFI
PAX_WOLF=$(tools/fetch-wolf) tests/mpx1     # first light: the wolf kernel on both compiler tiers, both firmwares
PAX_WOLF=$(tools/fetch-wolf) tests/mpx3-shell   # pelt at a prompt, typed sessions held to Linux
PAX_WOLF=$(tools/fetch-wolf) tests/mpx6-nvme    # NVMe disks held to Linux on QEMU: names, bytes, errors, / on NVMe
PAX_WOLF=$(tools/fetch-wolf) tests/mpx6-ahci    # SATA identity, DMA, large LBAs, no-write live boot, / on AHCI
tools/qemu-halt --elf K.elf --drive a.img --nvme n.img --marker halt K.iso   # vda and nvme0n1 beside the ISO; --boot-nvme boots from NVMe
PAX_ROOTDISK_BUS=nvme tools/rootdisk-leg mpx5-users --tier native --firmware bios   # a suite again with / on nvme0n1p2
tools/qemu-run --ahci disk.img,serial=MY-SATA-DISK,model=Test-SSD K.iso  # a SATA disk beside the ISO; --boot-ahci boots from SATA
```

Then, to use it rather than test it:

1. Build the disk that boots: `tools/mkdisk --gpt --kernel K.elf --root I.cpio 512M pax-disk.img`.
2. Boot it in a terminal with the SeaBIOS line under [A disk that boots](#a-disk-that-boots).
3. Type at pelt's prompt; `reboot` restarts on the same disk, `poweroff` powers off, `exit` (or Ctrl-D) writes `/`
   and halts. As a user, `reboot` and `poweroff` say `Operation not permitted`, as Linux's do.

The harness never installs anything: a missing tool is named and the tool stops. `tools/qemu-run` boots an image
headless and returns QEMU's status, `(v << 1) | 1` when the kernel writes `v` to the exit port, 0 for a reset or
triple fault, 124 for a timeout; `tools/qemu-halt` holds a kernel that halts to RIP inside `pax_halt` through QEMU's
monitor. Each tool's header comment states its usage; `qemu-run` and `qemu-gdb` print it with `--help`.

## What is in the image

The release and dev images carry the programs below. `/etc/pax-release` prints their exact input identities (the pin
files' digests, the games' source archives, the kernel's own ELF digest and `SOURCE_DATE_EPOCH`), and the boot banner
shows the kernel commit and the first eight digits of that file's SHA256. The kernel names itself on every boot, on the
line under `PAX: the console`: `kernel: <commit> sha256 <digest>, <n> bytes`, the commit `tools/build-kernel` wrote into
it and the SHA-256 of the file the boot loader loaded, so a transcript or a photo says which kernel ran; before its
first program it prints how long its boot took and how much of that the console spent drawing (`boot: …`).

| Program | What it is | Pin |
|---|---|---|
| wolf | the build compiler (`kernel/wolf.pin`) | 0.2.48 |
| wolf, dev | the dev image's compiler, `/usr/bin/wolf` (`user/wolf.pin`) | 0.2.39, `3fc86f7` |
| lupin | the reference interpreter for wolf, `/bin/lupin` | 0.1.61, `a10cbe57` |
| wolf-std | the standard library beside lupin, `/usr/share/wolf/std` | `77cf3210` |
| pelt | the POSIX shell, PID 1 at the dev and release images' console | `b80d6570` |
| boreutils | coreutils in wolf, 107 command binaries in `/bin` (`df` not yet) | `ff5396ad` |
| scent | grep in wolf: `/bin/scent`, with `grep` a link to it and `egrep` and `fgrep` its wrappers | `eb888dfc` |
| den | version control in wolf, Git's repository formats within den's documented limits: `/bin/den`, with `git` a link to it, and file/git/SSH/HTTPS wire | `a131d645` (its own wolf 0.2.41) |
| burrow | ssh in wolf: the client `/bin/ssh`, `/bin/burrow-keygen` (Ed25519) and the server `/bin/burrowd` | `user/burrow.pin` (wolf 0.2.39) |
| trash | a reversible rm in wolf: `/bin/trash` puts files in the user's `~/Trash`, and `trash-list`, `trash-restore`, `trash-rm` and `trash-empty` look after it | `c027df83` (wolf 0.2.38) |
| alpha | the service manager in wolf: `/bin/alpha` checks unit files (`alpha check`), runs them when the boot chooses alpha (`alpha manager`) and asks the running manager; the images ship units for burrowd, its host key and logd | `0a0fd615` (wolf 0.2.48) |
| pxg | the package manager, `/bin/pxg`; transactions on qualified non-live ordered-ext3 roots, the running system only at the package maintenance prompt | `e6101ba4` (v0.6.0; its own wolf 0.2.44 pin) |
| the root set | Mozilla's root store, as curl extracts it: `/etc/ssl/certs/ca-roots.der`, the roots den's HTTPS trusts | `cacert-2026-10-20` (`user/roots.pin`) |
| pxg's trust root | the package repository's production root, `/usr/share/paxage/pax.root.json`: the file `pxg init --pinned-root` takes | `1.root.json`, `c770e228` (`user/paxage-root.pin`) |
| yew | the editor, with embedded syntax definitions and themes | `cec65826` (wolf 0.2.36) |
| sniff | the debugger in wolf, gdb's commands: `/bin/sniff` | `6dd382d4` (wolf 0.2.38) |
| lope, aspen, lobo | the directory jumper, tree(1), the web server | `d65bb03c`, `096245c8`, `39788b86` |
| clef | the assembler in wolf, opt-in at `/usr/bin/clef` of the dev image | `user/clef.pin` |
| ligature | the linker in wolf, `/usr/bin/ligature` of the dev image, beside lld (lld stays the default) | `user/ligature.pin`, `38f080e7` |
| pack, cub, trail | three wolf games, installed by the installer into `~/Games/` with their source | `d6fd1ffb`, `16c42302`, `b51d854d` (engine `a3d39ae2` for all three) |

`yew` carries its syntax engine, seven built-in definitions (including `.lu`) and themes inside the binary;
no extra runtime directory or definition files need installing. `tools/mkyew` builds it with its own wolf 0.2.36
manifest, not either of PAX's compiler pins. The console starts programs with `TERM=linux` and
`COLORTERM=truecolor`, so yew draws its themes' 24-bit colours on the console, as over ssh from a 24-bit terminal.
`tests/mpx5-yew` records that default separately from the controlled truecolor keyword rows on Linux, PS/2, USB and
ssh. Ctrl+Alt+Up/Down add a cursor above or below **in H mode only** at this pin; the console's left-Alt key
delivery and the ssh byte path are baseline guards, not a change to yew's bindings.

`tools/mkpxg OUTDIR` builds the package manager from `user/pxg.pin` using its source tree's own toolchain,
not the image's compiler. The fixed pin's source archive digest is checked twice, and two separate source
checkouts must produce identical static bytes. Both images carry only the production `/bin/pxg` and a recovery copy of
the same bytes, `/usr/lib/pax-recovery/pxg`, never its failpoint or qualification probes. The source reports version 0.6.0 (`/bin/pxg --version`); its exact revision and archive
digest identify the qualification change. On PAX, a non-live synthetic root can initialize and transact only
when its own device supplies a live ordered journal proof. Fresh default installs already create ext3 with
that journal; `/home` is a directory on it. The running system `/` is refused with `live-root-unsupported` everywhere but at
the package maintenance prompt ([docs/BOOT.md](docs/BOOT.md), "Package recovery at boot"), and
ext2 preview roots remain refused with `unqualified-filesystem ext2-family (journal not qualified on PAX)`.
`/tmp` is tmpfs, not a suitable transaction root. This repin does not convert an existing ext2 installation
to ext3; filesystem migration or reinstall is separate work.

Both images carry the package repository's production trust root, `/usr/share/paxage/pax.root.json` (0644,
root's): version 1 of `https://pkg.lupp.us/pax/`'s root metadata, 2,305 bytes, sha256 `c770e228…b0f3`, the
fingerprint paxage's `docs/TRUST-ANCHOR.md` publishes apart from the repository, expiring 2027-11-24. It is
committed whole as `user/paxage-root/1.root.json` and pinned by `user/paxage-root.pin`; `tools/distribution-root`
refuses it unless it is the pin's digest and size, and `tests/distribution` holds the image's copy to the pin.
Nothing in the image reads it yet: it is the file `pxg init --pinned-root` takes, and the installer does not run
`pxg init`. The installer suite and `tests/distribution-install` use a digest-pinned, public, **test-only** signed
root at a fixed fixture clock; it is typed into test sessions, never shipped. Their profile-specific rows require
successful initialization and state verification in a fresh synthetic directory on default ext3, and named
ext2/live-root refusals without state creation on those refused roots.

The installer gate also bootstraps the packed production anchor in disposable trust state. A separate local
repository with test-only keys rehearses the first rotation: version 2 needs both 2-of-3 thresholds, and either
one alone must be refused without advancing the trusted state. The accepted rotation must also authenticate the
replacement timestamp, snapshot and targets. This is not a production rotation.

To qualify the first production rotation, use an image carrying version 1, check the installed anchor against
`user/paxage-root.pin` and paxage's published fingerprint, and use `/bin/pxg bootstrap --repo
https://pkg.lupp.us/pax/ --root /usr/share/paxage/pax.root.json --state STATE` with a fresh private `STATE`
while version 1 is valid. Record the selected version 1 and keep that state. After version 2 is published, run
`/bin/pxg update --repo https://pkg.lupp.us/pax/ --state STATE` with the image's TLS roots and the real clock.
Require `update ok`, root version 2 in the generation selected by `STATE/current`, and the exact version 2
bytes checked against the independently reviewed rotation fingerprint. Repeat the update and check that the
trusted root stays version 2 and the image's anchor is unchanged. A missing version 2, failed update or stale
metadata is not a pass. Do not replace the pinned file, reset the state or change the clock to make the test pass.

Every program is built from its own tree, static, and pinned by commit or by digest (`user/*.pin`); `tools/mk*` builds
each. `tools/mkdistribution VERIFIED_BASE.cpio BUILT_INPUTS NEW_OUT` assembles both image variants at one clean
commit: it rebuilds the kernel and the installer and verifies the supplied program outputs. The dev compiler is
`tools/mkwolf`'s built input, held to `user/wolf.sums`. The link-only `/usr/bin/cc` is built from `notes/px60/cc.rs`
by `tools/mkcc NEW_OUTDIR` (Linux x86-64, `user/wolf.pin`'s Rust and musl target, Ubuntu 24.04's GNU linker),
staged as `BUILT_INPUTS/cc/{cc,sums.txt}`, and held to `user/wolf-link.sums`. It translates both `-Wl,` and
`-Xlinker ARG`, including the layout-script flags wolf 0.2.41 and later emit. Only lld, the binary sysroot and
unchanged support files are kept from the digest-pinned prior dev payload. Every packed file has a build-time digest
inventory. trail's pinned commit measures U+259B, which its glyph list names, so the
[glyph-probe mismatch](https://github.com/wolffe-lang/trail/issues/8) no longer holds it back. Every ELF process
starts with a fixed 1 MiB initial stack, which `RLIMIT_STACK` reports.

Assembly also writes `release.package-map.tsv` and `dev.package-map.tsv`, with a
proposed package owner and exact archive metadata for every shipped path.
Companion per-package literals and carried-base lists are observational, not
installable packages or signed manifests. Missing and duplicate owners fail the
build; these side outputs change no archive bytes. See [the map format](docs/PACKAGE-MAP.md).

`tools/mkdistribution --latest[=OVERLAYS] VERIFIED_BASE.cpio NEW_OUT` builds the same two images from what is newest
instead of from the pins: every program's tree at its repository's trunk head when the build starts, lupin at its
newest release, and the dev compiler at its pin's release (a newer wolf release is refused until that pin moves),
built by `tools/mkwolf` or staged from `PAX_WOLF_INPUT`, held either way to `user/wolf.sums`. The link-only cc is built from the resolution's checkout,
with the same `tools/mkcc` and manifest check as a pinned build; `--latest-step LATEST cc` builds that input alone.
An OVERLAYS line, `COMPONENT REPOSITORY SHA RECORD`, builds one tree at a sha not yet on its trunk, and only when
RECORD is a green local gauntlet record of that repository at exactly that sha, or the word `ungated` (a head whose
gate has not cleared) with `PAX_LATEST_UNGATED=1`, stamped `unmerged`; any other overlay is refused by name before
anything is built (`tools/latest-resolve`, held by `tests/latest`). `/etc/pax-release` then names each
such tree as `NAME SHA merged` or `NAME SHA unmerged`, the checkout as `pax COMMIT merged|unmerged`, and the
resolution itself by its sha256 (`latest resolved …`); the install manifest's `release` line is that file's
sha256. A latest image is reproducible only from its resolution, never from the pins, so CI and lane records
always build from the pins. On a host whose holds are shorter than the whole build, `--latest-step[=OVERLAYS] LATEST
[INPUT...]` resolves once into LATEST and then builds the named inputs, a step at a time, and `--latest-from LATEST
VERIFIED_BASE.cpio NEW_OUT` assembles the images from them, all at the commit the resolution names.

Two things the shipped `grep` says that GNU's would not: `--help` and `--version` are scent's own prose, and a
diagnostic names the program as `grep:` whatever path ran it. `-r` and colour are refused by name until scent's next
milestone. Everything else on its first-milestone options is byte-identical to GNU grep 3.12 in the C locale.

`git` is den. `/bin/git` is a symbolic link to `/bin/den`, so `git --version` prints den's own line.
This ordinary source build is `den 0.1.0 (built with unrecorded compiler; local source build)`;
the builder separately verifies and records the source, compiler, interpreter and std identities in `source.txt`.
Den's component compiler is wolf 0.2.41, not a change to PAX's kernel or installed-development compiler.

Den supports its documented local verbs and file/git/SSH/HTTPS transports, `ls-remote` and `rev-parse`, and
bounded submodule operations. Disabled `.sample` hook files no longer prevent a commit; live hooks, user
editors, credential helpers and `gc` remain unsupported. Supply commit messages with `-m` or `-F`.
Dates can use POSIX local-zone rules, and UTC history rendering and missing-zone fallback need no zone database.
The upstream limits still apply. This source carries the [den#185](https://github.com/wolffe-lang/den/issues/185)
pre-write merge-obstruction fix: the port witness requires the ordinary refusal with every byte and mode
unchanged, without a known-failure allowance. The merge-safety defect predates this repin and is also
reproduced with the previous Den pin.

`tests/mpx5-den` holds root and user sessions, disk contents and object identities to the same static binary on
Linux and to independent format checks. Its additional standard/minimal prepared roots check hook samples,
zone-free dates, gitlinks, symlink pulls, missing helpers and complete before/after merge state. The test-only
byte witness is not installed in distribution roots. `tests/distribution-den` still commits on an installed disk,
reboots and reads its repository back. These checks do not promise arbitrary Git command parity.

The current pin's scope is no row worse than the previous pin, with the merge refusal now correct.
Each 80-case Linux or PAX context requires 64 PASS, exactly 16 FAIL and four identity PASS records.
The failures are only the absent upload-pack and ssh rows across the eight variants: unchanged from the
old pin, tracked in [den#190](https://github.com/wolffe-lang/den/issues/190). They still answer 2 with
`den: wire: io` or `den: wire: Unsupported(ls-remote: io)`, empty stdout and empty unchanged snapshots,
rather than Git's 128/fatal diagnostics. Every byte and exit is checked; even a changed 128 is a mismatch
until the pin's expectation changes deliberately. The raw suite retains exit 1 and those rows remain FAIL,
not KNOWN-FAIL. CI's separate `tests/mpx5-den.d/ci-qualified` adapter returns a qualification success only
after the exact scope, all 17 legacy D/L/R predicates per requested leg, completed boots and disk guards hold;
it retains the underlying exit and raw records beside its qualification result.

**Remotes on one machine.** den's `file://` remotes work at the console. den runs a remote's service as a program,
`$DEN_UPLOAD_PACK` or `$DEN_RECEIVE_PACK` with the repository's path, and Git's `git-upload-pack` and
`git-receive-pack` from `PATH` when they are unset. PAX has no Git, so it installs those two names as den's own
wrappers, `/bin/git-upload-pack` and `/bin/git-receive-pack`, each two lines (`exec /bin/den upload-pack "$1"`,
and `receive-pack` likewise), and sets neither variable, so every shell finds them:

```sh
den clone -q --bare file:///home/pax/src /home/pax/hub.git   # a bare repository to push to
cd /home/pax/src
den remote add origin file:///home/pax/hub.git
den push -u origin main
den clone -q file:///home/pax/hub.git /home/pax/work         # then fetch, pull --no-rebase and push
```

Name a remote by a `file:///absolute/path` URL (den refuses a plain path), and push only to a bare repository
(den's receive-pack takes no other). Once a branch tracks a remote, `status` and `branch -vv` name it as Git does
(`Your branch is up to date with 'origin/main'.`).
`git://` remotes go over the network stack, which the console kernel every image boots starts: `den daemon
--enable-receive-pack BASE PORT` serves one connection on 127.0.0.1 from a bare repository holding
`git-daemon-export-ok`, and a clone or push through `git://127.0.0.1:PORT/…` then works at the console.
`tests/mpx5-den` types all of this at PAX as root and as `pax`, under `/tmp` and on the ext2 `/home`, and holds
every answer, object id and ref to the same keys typed on Linux.

Until px104 the wrappers lived in `/usr/libexec/den` and `/etc/shrc` exported the two variables naming them, as px100
decided; px104 changed that decision. den's ssh transport sends the same program word to the far side, so a console
shell asked the server to run `/usr/libexec/den/receive-pack '…'` where a Git server expects `git-receive-pack '…'`.
An upgrade replaces an `/etc/shrc` you never changed; if you
changed yours, the upgrade keeps it and writes the new one beside it as `/etc/shrc.pax-new`: delete these two lines
from yours (the new text is in the `.pax-new` file):

```sh
export DEN_UPLOAD_PACK=/usr/libexec/den/upload-pack
export DEN_RECEIVE_PACK=/usr/libexec/den/receive-pack
```

**Pushing to GitHub.** den pushes over HTTPS and over SSH from the console, through the network it starts (below).
Names resolve as on Linux: the lease (or `/etc/pax-net`'s static line) writes `/etc/resolv.conf`, and the C
library (glibc's in den and burrow, musl's in a program `wolf build` makes on the box) reads `/etc/hosts` first, so
a line there (`140.82.112.3 github.com`, an address of GitHub's published ranges) is the fallback when no DNS server
answers.

- **HTTPS** checks the server against `/etc/ssl/certs/ca-roots.der`, Mozilla's root store as curl publishes it
  (dated 2026-10-20, 118 certificates; the Mozilla Public License 2.0; `user/roots.pin`), which `/etc/shrc` names
  as `DEN_TLS_ROOTS`; a server whose chain reaches no root in it is refused by the TLS client's own name (`TLS
  issuer_mismatch`). The credential is a GitHub token: den reads `DEN_HTTP_TOKEN`, or asks for it at the terminal
  (`Token: `, with no echo) when stdin is one, and never writes it anywhere.

  ```sh
  den clone -q https://github.com/OWNER/REPO.git repo
  cd repo && den commit -a -m '…' && den push -q origin main   # asks `Token: ` unless DEN_HTTP_TOKEN is set
  ```
- **SSH** goes through burrow, the org's ssh client, installed as `/bin/ssh` with `/bin/burrow-keygen`: den runs
  `ssh` from `PATH` (it reads no `GIT_SSH` or `core.sshCommand`). Make a key on PAX and add its public line to
  GitHub (a deploy key or your account's), or copy a key you have (an unencrypted Ed25519 key in OpenSSH's format,
  mode 0600). GitHub's published host key is pinned in `/etc/ssh/ssh_known_hosts`, which burrow reads after
  `~/.ssh`'s own files (an older burrow read only `~/.ssh`'s, hence the `~/.ssh/config` line below, which is now
  harmless). A server answering for github.com with another key is refused by name (`host_key_changed`).

  ```sh
  mkdir -p ~/.ssh && chmod 700 ~/.ssh
  burrow-keygen -t ed25519 -f ~/.ssh/id_ed25519      # then: burrow-keygen -y -f ~/.ssh/id_ed25519 to GitHub
  printf 'Host github.com\n\tUserKnownHostsFile ~/.ssh/known_hosts /etc/ssh/ssh_known_hosts\n' > ~/.ssh/config
  den clone -q git@github.com:OWNER/REPO.git repo
  ```

Nothing secret ships: the images carry no token and no key, and a key made on the live medium is gone at reboot
unless `~` is on a disk. `den ls-remote` and `den rev-parse` are available within den's documented bounds;
`den fetch origin`, then `den log -n 1 --pretty=oneline --no-decorate origin/BRANCH`, also shows what a push left,
and `den fetch --prune origin` drops a branch
the far side no longer has. `tests/mpx4-console-push` types these steps at the console against fixtures that answer as
github.com (den's own HTTPS fixture and OpenSSH's sshd, a DNS server of the suite's own), holds each to Git's
answers for the same steps on Linux, and, given a repository on GitHub in its environment, pushes there.

## Logging in to PAX over ssh

`burrowd`, burrow's server, starts at every boot: `/etc/pax-boot.d/burrowd`, which pid 1 runs before the first prompt
(`/bin/init` on an installed system, the live entry on the stick), makes the machine's host key at its first boot
(`/etc/burrowd/ssh_host_ed25519_key`, from the CPU's RDRAND through `/dev/urandom`, and none on a machine without
RDRAND, where `/dev/urandom` refuses: `/proc/pax-random`; no image ships one), prints its
fingerprint on the console at every boot, and starts burrowd again a second after it ends. On an installed system it
listens on every address (the installer writes `ListenAddress 0.0.0.0` into `/etc/burrowd/burrowd_config`), so
another machine on the LAN reaches it; on the live stick it listens on `127.0.0.1` alone. The machine is behind its
router, which forwards nothing to it: nothing outside the LAN reaches it.

- **Nobody logs in until the owner says so.** No image ships `/etc/shadow` or an `authorized_keys`. An account logs
  in with its password (`passwd` sets one) or with a key in its `~/.ssh/authorized_keys` (mode 0600, `~/.ssh` 0700,
  as `sshd(8)`'s StrictModes has them). An account whose password is locked (`passwd -l`, or the installer's `n` at
  its password question) is refused every way, a key included, until `passwd` gives it a password. Root is refused
  always: log in as yourself and use `sudo`.
- **From another machine,** with `ssh` (OpenSSH 9.6 or later, or burrow): compare the fingerprint the console printed
  at boot (`burrow-keygen -l -f /etc/burrowd/ssh_host_ed25519_key` prints it again) with the one `ssh` shows, then:

  ```sh
  ssh pax@ADDRESS ls                                   # the account's password, the first time
  ssh pax@ADDRESS 'mkdir -p .ssh && chmod 700 .ssh && cat >> .ssh/authorized_keys && chmod 600 .ssh/authorized_keys' < ~/.ssh/id_ed25519.pub
  ssh pax@ADDRESS 'den init -q --bare repo.git'        # then: git push pax@ADDRESS:repo.git main
  ```

  A command runs as the account through its shell: `ssh pax@ADDRESS ls` works. It has the variables `/etc/shrc`
  exports for the console (`WOLF_STD`, `LUPIN_STD`, `DEN_TLS_ROOTS`): burrowd's configuration sets them with
  `SetEnv`, a line written from `/etc/shrc` when the image is built, so `ssh pax@ADDRESS wolf build hello.lu` works
  as at the console, with no `. /etc/shrc;` before it (pax#334).

  **A terminal over ssh.** `ssh pax@ADDRESS` from a terminal gives the account's login shell on a pseudo-terminal of
  its own (`tty` names `/dev/pts/N`): pelt's prompt and line editing, job control (Ctrl-Z stops the foreground
  program and `jobs` lists it), Ctrl-C and Ctrl-\ end the foreground program, and the window size is your
  terminal's and follows it when you resize the window (`stty size`). A bare `sudo` in that session asks for your
  password there. `ssh -T pax@ADDRESS`
  asks for no terminal: the shell then has no prompt and no line editing, and `exit` ends it.

  **A command with no terminal** (`ssh pax@ADDRESS COMMAND`, no `-t`) runs in a session of its own with no
  controlling terminal: `tty` says `not a tty`, and a bare `sudo` there finds no terminal to ask on and says so
  (`a terminal is required to read the password`). For a command, run `sudo -k -S` with the password on standard
  input (as "Upgrading over ssh" below does), or `ssh -t` and type it. `-S` reads the password from standard input;
  `-k` reads and writes no remembered password. Without `-k`, `sudo` remembers a password for five minutes, keyed
  by the terminal and its session, or with no terminal by the program that ran it.

  pelt's prompt uses the system hostname. The installer saves it in `/etc/hostname`; PAX reads it at boot
  and uses `pax` if the file is absent or invalid. Upgrades leave the file alone. Not yet: PAX's own `ssh`
  (burrow's client) asks for no terminal, so from PAX to another machine a session has none.

  At the console, `sudo` works as anywhere. git's
  `git-upload-pack` and `git-receive-pack` are den's, so `git clone`, `fetch` and `push` work as against a Linux
  host. Passwords are checked against `/etc/shadow` (crypt(5)'s `$7$`, as `passwd` writes them), one at a time.
- **The log** is `/var/log/burrowd.log`, root's: `sudo cat /var/log/burrowd.log`. One line per connection: the time,
  the user, the key's fingerprint or `key password`, the outcome by name, the exit status. The client's address
  reads `UNKNOWN` until wolf-std can ask the kernel for it. `kill $(cat /var/run/burrowd.pid)` restarts burrowd with a
  changed configuration.

`tests/mpx5-burrowd` boots an installed-shaped PAX on a tap the rig leases it an address on, and holds commands, both
logins, the refusals, git and a restart to the same through OpenSSH's `sshd` on Linux; a command's environment (the
console's variables, held to `sshd` given the same `SetEnv` line) and a `wolf build` over ssh with no prefix; a second
boot keeps the host key; a terminal over ssh (B19-B27: the prompt, `tty`, the window size and a resize, Ctrl-C,
Ctrl-\ and Ctrl-Z reaching the foreground program, a bare `sudo` asking on the session, the pty given back, burrowd
with SIGINT and SIGQUIT at their defaults); the
stick's shape is refused from the LAN and answered on loopback.

## Booting PAX

PAX boots through the Limine protocol (`docs/BOOT.md` says why). Limine is fetched from its release by digest, never
built here. There are four ways to boot, from least to most durable.

### From the ISO

The default: everything the image holds is in memory and gone at the next boot.

```sh
tools/qemu-run --firmware uefi build/mpx1/native/kmain.iso; echo $?
tools/expect-serial build/serial.log PAX "firmware: uefi"
tools/qemu-gdb build/pax-stub.iso build/stub/pax-stub.elf     # gdb, frozen at reset
```

### A disk beside the image

Give QEMU an ext2 image as a virtio block device and the kernel mounts it where the image's `/etc/fstab` says, the
playground's at `/home`:

```sh
tools/mkdisk --home 128M pax-home.img
qemu-system-x86_64 -machine q35 -cpu max -m 512M -display cocoa \
    -serial file:serial.log -nic none -cdrom IMAGE.iso \
    -drive file=pax-home.img,if=none,id=d0,format=raw -device virtio-blk-pci,drive=d0
```

Without `-no-reboot`, root's `reboot` restarts the machine and the same disk boots again. Between boots, `e2fsck -fn
pax-home.img` and `debugfs` read it on the host: the file is the file system, with no partition table.

An extent-mapped volume (ext4's extent trees, made by `paxext2 --extents` or by `mke2fs -t ext4` without 64bit,
flex_bg, metadata_csum, huge_file, dir_index, dir_nlink, ext_attr, extra_isize and resize_inode) is recognised
when the mount names `ext4`: `mount -t ext4`, an fstab line, or `rootfstype=ext4`. Its files, directories and links
read through their trees; a damaged tree, directory or link answers EIO on its own path. Unsupported features are refused.
PAX checks a journal that needs recovery before replaying it, then finishes what the volume's orphan list says was cut
short: a deleted file is freed, a file being shortened is cut to its size. A damaged list is refused by name. PAX puts
nothing on the list itself yet: a power cut while it shortens a file of many pieces leaves the file at a size between the
old and the new, and one while it deletes such a file leaves its space in use until `e2fsck -f` runs.
A node's eh_max is the room the node has or one or two under it, which e2fsck accepts (measured at rooms of 4, 84
and 340 entries) and Linux reads; any other value is damage. Volumes of 1 and 4 KiB blocks are held to rows; 2 KiB
blocks are admitted and take the same rule (a room of 169), but no row or measurement covers them yet. Linux, reading
the same damaged images, answers differently in three ways that are kept on purpose. It says EUCLEAN for most damage
(ENODATA for a file flagged encrypted) and refuses some of it when the file is opened; PAX says EIO, mostly at the
read. It lists a directory with a hole in it as complete and calls a name in the hole absent; PAX answers EIO,
because a missing directory block cannot prove a name is not there. It reads a tree whose eh_max is three or more
under the room, which e2fsck calls corrupt; PAX answers EIO. A mapped page whose blocks cannot be read still maps
as zeros, as it does on ext2 and ext3, where Linux answers SIGBUS; that is to be fixed separately (pax#571).
The writable profile uses a journal and 4 KiB blocks in groups of 32,768. The installer still defaults to ext3.
A directory Linux made with extents grows as a file does. Directories PAX makes, and those of `paxext2 --ext4-root`,
use the indirect map; files, long symbolic links and the journal use extents.

An ext2 or ext3 inode carrying ext4's EXTENTS_FL or INLINE_DATA_FL is damage, as e2fsck calls it on every inode type,
and is never read as block pointers: its name answers EIO with a line naming the device, the inode and the flag
(`ext2: vda: inode 14: EXTENTS_FL on a volume without the extent feature, i_flags 0x…`), and a root or ext3 journal
inode carrying one refuses the mount by name. Valid ext2 and ext3 volumes carry neither flag. Linux, reading the same
copies, depends on its driver. Its ext4 subsystem (which mounts ext3, and ext2 on kernels built without the ext2
driver) answers EUCLEAN for EXTENTS_FL on a file, directory, slow link, root or journal and records the error on the
disk even read-only, but reads a fast link carrying EXTENTS_FL and ignores INLINE_DATA_FL. Its own ext2 driver ignores
both flags and reads every such inode as block pointers. PAX answers EIO in each case and writes nothing on a
read-only mount. A read-write unmount after such damage leaves an ext2 volume not cleanly unmounted; a journalled
volume's state is left as it was, as for its other damage.

### A disk that boots

One file, no ISO. `tools/mkdisk --gpt` writes a GPT disk with an EFI system partition (Limine, the kernel, the
initramfs), a BIOS boot partition for Limine's stage 2 and an ext2 partition 2; with `--root` the whole system is
installed onto partition 2 at build time, every mode, owner and time from the archive's own headers, and the kernel
mounts it as `/` from `root=` on Limine's command line (`/dev/vda2`, `PARTUUID=`, `UUID=`, `ro`, `rw`, in Linux's
spellings) with no initramfs. The root is ext3 by default since the journal was added; `--no-journal` makes an ext2 one.

A writable journalled mount, writable remount or journal replay requires a successful device flush barrier before
its first write. The internal journal must be version 2, belong to this filesystem's UUID and have one user; only
its revoke feature is supported. Unsupported feature words, external-journal identifiers, a recorded journal
error and a log start (`s_start`) outside the log's blocks are refused by name, without falling back to plain writes;
a refused start writes nothing, so the log is kept for an offline check. While a volume's journal is live (read-write,
not failed), `/proc/fs/jbd2/<device>-<journal inode>` is there, and `/sys/dev/block/<major>:<minor>` names every
disk and partition. pxg now reads that native PAX proof, binding live state, device numbers, journal inode
and ordered mode to the candidate non-live root's own device; it does not grant live-root mutation permission.

On a volume mounted or remounted writable, a journal write, barrier, checkpoint or bitmap-snapshot failure aborts that
journal. Later syncs return `EIO`, further mutation is refused, and a failed unmount keeps ownership of its recovery state.
A failed write counts against every journalled volume whose sectors it reached, however it was made (the volume's own
writes, the cache writing one volume's blocks while another reads, a raw write through the disk's or a partition's
node), and a failed FLUSH against every journalled volume on that disk; a failed read counts against its own volume,
except a regular file's bytes read for a reader (the reader gets `EIO` or a short count), a raw read through a device
node, and a checked extent planning read. A failure on one partition no longer aborts another partition's journal.
A failure counts while the volume is writable, including an unmount's or remount's last
superblock write or barrier after the journal has closed, even when a retry of that write succeeds: the call returns
`EIO` and the volume stays mounted and claimed, so it cannot be mounted again in the same boot. A write, hole punch,
truncate or `O_TRUNC` open in progress when the journal aborts returns `EIO` (a write that had already written earlier
blocks returns their count), and nothing more is written. Reboot recovery is needed before writes can resume.
A commit is counted, and `fsync` answers 0, only after its commit block and the FLUSH after it are on the disk: a
barrier or end mark the disk's write queue cannot take aborts the journal. A disk whose queue memory (132 KiB) cannot
be had whole when it comes up writes and waits for each request as it is made.

A barrier that fails before anything is written is a refusal, not a failed writable volume: a writable mount, or a
writable remount of a read-only volume, returns `EIO` and writes nothing. A read-only volume stays read-only, refuses
syncs from then on, and can still be unmounted, since it has nothing unwritten; a later mount must pass its own barrier
before its first write. Ordered data does not roll back an unsynced overwrite of an
already allocated file block, and the `ext3` mount label alone is not a descriptor-bound journal-health answer.
Plain ext2 keeps its existing behavior on a device without flush support, but its mount warns that successful sync
is not a durability guarantee.

```sh
tools/mkdisk --gpt --kernel K.elf --root I.cpio 512M pax-disk.img
```

Under BIOS (SeaBIOS):

```sh
qemu-system-x86_64 -machine q35 -cpu max -m 512M -nographic -nic none \
    -drive file=pax-disk.img,if=none,id=d0,format=raw -device virtio-blk-pci,drive=d0,bootindex=0
```

Under UEFI, with the edk2 firmware Homebrew's QEMU ships as a read-only flash (`-bios` with this file is refused):

```sh
qemu-system-x86_64 -machine q35 -cpu max -m 512M -nographic -nic none \
    -drive if=pflash,format=raw,unit=0,readonly=on,file=/opt/homebrew/share/qemu/edk2-x86_64-code.fd \
    -drive file=pax-disk.img,if=none,id=d0,format=raw -device virtio-blk-pci,drive=d0,bootindex=0
```

What to know at the prompt:

- `-nographic` puts COM1 and QEMU's monitor on the terminal: Ctrl-A x quits QEMU, Ctrl-A c switches to the monitor
  and back, and Ctrl-C reaches PAX.
- `/` is the disk, so what you change anywhere lasts (`/etc`, `/root`, `/home/pax`, `/bin`), but for `/tmp`, which is
  memory. Try `echo hello > /etc/motd`, `lope add /usr/share/tunes`, `cat > notes.txt`, then `reboot`: all three are
  there on the next boot. `cat /proc/self/mounts` shows `/dev/root` at `/`; `cat /proc/partitions` shows the table
  PAX read.
- `exit` (or Ctrl-D at the prompt) sends every process SIGTERM, then SIGKILL after two seconds, writes every volume and
  unmounts it, `/` last, marked clean. On the host, `dumpe2fs -h` of partition 2 then says `clean`.
- **Closing QEMU without `exit` (Ctrl-A x, the window, the terminal) is a power cut.** What the last five seconds wrote
  may be lost, writes through a shared file mapping included. A limit until pax#136: while a file stays mapped shared
  and writable, each 5-second flush writes every page the mapping has touched again, whether or not it changed. A
  journalled root is replayed at the next boot before anything reads it; an ext2 root stays `not cleanly
  unmounted` until an offline check repairs it: `fsck.ext2 -y /dev/vda2` from the rescue archive, or `e2fsck -fy` of
  partition 2 on the host (it starts at `--esp` + 2 MiB).
- A second and third disk: `tools/qemu-run --drive a.img --drive b.img` (repeatable; `FILE,ro` for read-only). PAX
  names them `vdb` and `vdc` in PCI slot order, and `/dev` holds a node for every disk and partition.

### The live USB stick

`tools/mkdisk --usb` writes a reproducible raw GPT image with one FAT32 EFI system partition and a reserved Limine BIOS
partition; the supplied initramfs is preserved byte for byte, so the whole live system and any installer or games
payload stay in memory. The live entry accepts `root` with no password and starts pelt; it changes no installed
account and provides no authentication. It boots `quiet`: no line for a program's ordinary life on the screen the
installer draws on.

```sh
tools/mkdisk --usb --kernel K.elf --initramfs I.cpio --conf boot/limine-usb.conf pax-stick.img
tools/qemu-run --firmware uefi --usb-stick pax-stick.img       # xHCI mass storage, no CD-ROM, no virtio disk
tools/usb-write --dry-run pax-stick.img /dev/sdX               # inspect a removable target; the write is yours to do
PAX_WOLF=$(tools/fetch-wolf) tests/usb-stick --tier native     # BIOS and UEFI, the quiet live login, Linux mounting the ESP
```

Physical writes and real-machine boots are not tested here. See
[The live USB stick](docs/BOOT.md#the-live-usb-stick).

For a desktop trial, add the bare word `pax.noblock` to the live entry.
Internal disk controllers are left alone and USB storage still works.
Check `noblock 1` in `/proc/pax-boot`.
A malformed or repeated option halts before PCI discovery.

For a machine that resets with nothing on the screen, `boot/limine-triage.conf` builds a triage stick (px77d): with
the command-line word `triage` the kernel installs its own exception table on an interrupt stack and turns machine
checks on as its first act, draws a numbered box at each early step and the firmware's handover in a band under the
console, and draws any fault in large hex and halts instead of resetting; further words turn one suspect off at a
time (`nofb`, `fxsave`, `low4g`, `keeplint0`, `noxhci`, `noblock`, `nosound`) or one of triage's own effects
(`noidt`, `nomce`, `nodraw`, `fullh`, `boot/limine-bisect.conf`). Without the word nothing of it runs.
`tests/mpx6-triage` (the firmware suite's F10) boots every word under QEMU. Since px77d the live kernel loads its own
exception table, with the NMI and the machine check on stacks of their own, and turns machine checks on as its first
act, so an NMI arriving during the boot is logged and survived and a machine check is a named panic with its banks,
never a silent reset (`tests/mpx6-nmi`, F11; `boot/limine-fix.conf` builds the stick that carries it).

**When a boot goes black** (px118, `notes/px118-boot-diagnosis.md`, its last section the page for a person at the
machine). Limine's menu shows for five seconds on the stick and on an installed disk, with its verbose loading lines
(and on a serial port where there is one), so a screen black before the menu is told from one black after it. The
console kernel beeps twice: high at its entry, before it touches the framebuffer, and low when its console has drawn
its first line. Silence tells you nothing without a working speaker. A framebuffer it will not
draw on (none, or not 32-bit RGB 8:8:8) is judged at the entry and heard as three pips right after the high beep: the
kernel then runs blind (`pax.nobeep` silences them all). At each stage (entered, drawn, memory, framebuffer, devices,
root, init, end) it writes the stage to port 0x80 (a board's POST-code display shows `11` to `88`, or `1E` to `8E`
when the screen was refused), to eight bytes of CMOS (0x78-0x7f, claimed only when they
read zero, never written when they hold another's bytes; `pax.nomarks` turns that off) and to a log of its console
kept in memory a reset may leave. Every boot names the framebuffer it was handed (size, bits a pixel, pitch, colour
masks, physical address) and, when it refused it, why. The next boot says on the screen how the previous one ended
(`marks: boot N; the previous boot, N-1, stopped at STAGE`, with `, its screen refused` when it ran blind), offers it
as `/proc/pax-boot` and `/proc/pax-bootlog`, and its first program
writes it to `/var/log/boot.log` (root's, with the previous boot's console when it survived) and
`/var/log/boot.summary`; `pax-boot-status` lists the last ten boots for anyone. `tests/mpx6-bootlog` holds all of it
under QEMU, both firmwares.

After the menu, the board can also show the [steps before the first line](docs/BOOT.md#reading-the-boards-two-digits-when-the-screen-stays-black),
starting at `90`. For example, `19` is the screen clear and `CE` a page fault. The `memory tail:` line in the kernel
log names the last region the loader listed. Type 7 there means a framebuffer; compare the base with the address
in `/proc/pax-boot` to see whether it is the one the console uses. If the loader did not map the whole screen
writable, PAX keeps the early text and draws it once it has built its own page tables. The board shows `27` for
this deferral, skips `22` and shows `44` when the console attaches.

### The guided installer

`pax-install` inventories the real block nodes, shows a read-only plan, names the target by model, serial, size and node,
and writes only after the word `yes` (anything else cancels). After choosing the disk, enter the user name
([Guided installation](docs/BOOT.md#guided-installation)). There is no file system question.

Run `pax-install --disks` from the live system to browse the disks without starting an install. The preview shows
model, serial, capacity, the verified GPT or MBR table, and recognized ext and FAT32 filesystem labels. It marks
blocked disks with their reason, including the install medium and disks in use. Type `n` or `p` to move between
pages, the displayed disk number to select a permitted disk for this preview, or `q` to exit. Press Enter after
each reply. A selection ends the preview without saving a choice or writing to any disk.

Use `pax-install --layout` to continue from disk choice to a read-only layout preview. It shows the existing whole-disk
ext3 layout, the partitions it would remove and create, and which existing filesystems and labels would be lost.
The preview requires the standard GPT that `paxpart plan` supports. An unpartitioned or MBR disk can be inspected,
but does not have a selectable draft. Choosing a layout ends the preview without starting installation.

- To select a preview, start with `pax-install --ext2-preview` (no journal) or `pax-install --ext4-preview`
  (512 MiB EFI partition and a 16 MiB journal). The summary names the chosen profile;

- ext3 is the default in the guided flow, `--dry-run` and `--install`; each profile's plan has its own confirmation
  token, an ext2 plan's byte for byte the earlier installers', so no ext2 token installs ext3; an ext3 root under
  64 MiB is refused by name before any write; an existing ext2 install is never converted, and its upgrade keeps
  `limine.conf` and `/etc/fstab` as they were;

- an interrupted installation cannot resume. If power fails while the installer is writing, boot from the install
  medium and start again. A journal protects a mounted file system, not a format in progress;
- whole-disk fresh installs only, 512-byte sectors, root volumes up to 16 TiB less one 4 KiB block;
  larger targets keep that root size and name the remaining space as unused in the plan;
- the running root's disk, mounted disks, read-only targets and disks of 4096-byte logical sectors are refused by name;
- it asks for a user name and whether to install the three games, staged offline with their source and their engine's,
  and, after the confirmation, whether to set root's password and the user's (each a `passwd` run, or the account
  left locked), and makes the user a member of group `sudo` ([Passwords](#passwords-login-su-and-sudo));
  neither answer fetches anything; the games answer alone decides the install from the verified payload (the live
  demo's marked Games directory is never copied implicitly), and a custom source tree with a Games directory already
  present is still refused;
- it writes with `paxgpt`, `paxfat` and `paxext2`, PAX's own disk tools (below), not embedded formatters;
- a used disk is fine: after the new table and before any formatter or Limine, it zeroes the BIOS boot partition
  whole (an older install's first partition at sector 2048 leaves its file system there, and Limine refuses to
  install over one), the first and last MiB of the EFI partition and the root, the first MiB outside the table and
  the log, and the sectors before the backup table, each a phase of the plan and the log
  ([A used disk](docs/BOOT.md#a-used-disk-px86));
- it writes only to a disk whose model and serial are on the install allow-list, `/pax/install-targets` on the boot
  stick (shipped naming no disk; one `model=… serial=…` line a disk, copied from Linux's
  `/sys/block/sdX/device/{model,serial}`); every other disk is listed and refused by name, and the running root, a
  mounted or read-only disk and the stick are refused before the list is read; `pax-install --check` shows it all
  and writes nothing;
- it appends its transcript to `/pax/logs/install-<n>.txt` on the stick after every step, ending with the SHA-256 of
  the first MiB of each partition it wrote, for a machine with no serial port;
- what the stick wrote while it ran stays on the stick: its DHCP lease (`/var/lib/dhcp`), `/etc/resolv.conf`,
  `sudo`'s log, and root's dotfiles and `/Trash` (root's home is `/`: the shell's history, lope's store, what `trash`
  put aside) are never copied to an
  install or an upgrade, nor listed in its manifest; the installed system writes its own;
- an install made from the live stick boots to the console's login (`/bin/login`, which execs `/bin/init`, so
  `exit` logs out: "Logging out" above), not the stick's passwordless entry: root or the new
  user, with their passwords, or root with none while every account is locked (the first-boot rule above). As
  Linux's `login` does, the login gives the terminal to the account it logs in (its user, its primary group, mode
  0600), so what the user opens by name, such as `/dev/stdout` or `/dev/stderr`, is theirs to open.

The installer and the installed tree are tested on separate QEMU virtio disks under BIOS and UEFI, including reboot
persistence, and on used ones (an old ESP and root, an old root and swap, an old live image; `tools/used-disk`), each
left with no signature but PAX's. The merge gate (`tier full`) also installs onto a sparse 500 GB disk and `tier all`
onto 4 TB, each target then booted alone under both firmwares. `tests/mpx6-kasumi` (`tier full`) runs the whole path
on a QEMU machine shaped like the CachyOS host: OVMF, no serial port, the stick and the keyboard on one xHCI controller, an NVMe
disk for CachyOS and three SATA disks; it installs to the listed disk through the keyboard, boots it alone, logs in
and reads back a file written before the reboot, and holds every other disk byte-identical, then does it all again
onto a used 1 TB disk shaped like the CachyOS host's own target. Nothing here is a claim about a real machine:
[docs/INSTALL-METAL.md](docs/INSTALL-METAL.md) is the runbook for the CachyOS host. See
[Guided installation](docs/BOOT.md#guided-installation).

### What an upgrade does, and when it stops

An upgrade, from the stick or sent over ssh, is whole or not at all. It works in three parts.

1. **It writes everything new beside the old.** Each new or changed file is written as `PATH.pax-tmp` and read back.
   No installed file changes. The installed root needs room for all of the new files at once, beside the old ones.
2. **It decides, in one write** of the boot configuration on the EFI partition.
3. **It switches the files into place**, saves the boot files, and puts the boot configuration back.

**If something fails in the first part**, the screen says `The upgrade did not happen. Every installed file is as it
was.` and then the reason: not enough space, a file it cannot read, a write the disk refused. Fix that and run the
upgrade again. **If the power goes in the first part**, the old system starts as before; run the upgrade again (a
staged upgrade tries once more by itself).

**From the second part on, the upgrade will be finished.** If the power goes, switch the machine on again. There is
nothing to choose in the boot menu: its only entry finishes the upgrade, and no other program runs until it has. The
screen shows:

    PAX is finishing an upgrade of this machine. If it is switched off, it carries on at the next start.
    Finishing the upgrade: 51 of 1029
    ...
    Saved EFI boot file: /boot/pax
    The upgrade is finished. Starting the new system.

and the machine restarts into the new system. It asks nothing. It can be switched off at any time; it carries on where
it was. A staged upgrade cannot be asked about over ssh while this runs, since no system is up.

**If it stops**, the screen names the file and the reason:

    The upgrade is decided but not finished at /usr/bin/example: I/O error. This machine runs nothing else until it is
    finished, and tries again at the next start.
    Type t and press Enter to try again, or p and press Enter to power off.

- Type `t` first. A disk that failed once may answer the next time.
- If it stops at the same place, power off and check the disk from other media: boot a PAX stick, leave the installed
  root unmounted and run `e2fsck -f` on it. Then start the machine without the stick; it tries again by itself.
- You can also finish from the upgrade stick **of the same image**: choose `PAX: upgrade the installed system` and run
  `pax-install --upgrade`. It finishes without asking for the confirmation again. A stick of another image refuses,
  and names both.
- `... is neither old nor new` means a prepared file is gone or changed. Check the disk as above. If it still says so,
  the files it names have to be restored by hand or the system installed again.

**Other stops, before anything is written.** `... are one file that counts one name` means a power cut left an ext2
root with a damaged directory entry: run `e2fsck -f` from other media, then upgrade again.

**A BIOS machine and a new boot loader.** When an upgrade changes the boot loader on a machine that boots by BIOS,
there is a short time, from the loader's file being saved until its boot sectors are written, when a power cut leaves
the machine unable to start by itself. Start it from the upgrade stick and run `pax-install --upgrade`: it finishes,
and the machine starts again. UEFI machines have no such time.

**What this does not cover.** A disk that reports writes as saved and then loses them is beyond what the upgrade can
see.

### Upgrading over ssh

An installed PAX that already has `pax-upgrade` (the stick that brings it installs or upgrades as before) takes a
newer image from another machine on the network and upgrades itself from it at the next boot, the stick staying in the
drawer. What is sent is the image's archive, `pax-dev-COMMIT.cpio` (or `pax-COMMIT.cpio` for the release image), the
same bytes a stick from that build carries at `/boot/initramfs.cpio`; its sha256 is in the build's `sha256.txt`. The
installed root needs about twice the archive's size free. Three commands, from the other machine, as your own account
(a member of group `sudo` with a password):

    ssh YOU@HOST 'pax-upgrade receive --sha256 DIGEST' < pax-dev-COMMIT.cpio
    read -s PASSWORD; printf '%s\n' "$PASSWORD" | ssh YOU@HOST "sudo -k -S -p '' pax-upgrade arm --reboot"
    ssh YOU@HOST pax-upgrade status

- `receive` needs no root. It writes what arrives to `~/.pax-upgrade/`, hashes it as it arrives and again when it
  reads it back, and keeps it only when both are the digest you gave; anything else keeps nothing, so send it again.
- `arm` is root's. Before staging the archive, it checks the receipt, the target, and space on both the root and
  EFI partitions. It refuses the installed image or one built before it, a disk with no model or serial, an
  archive with no boot entry of its own, an edited EFI `limine.conf`, a second arm, and a caller who is not root.
  It names paths the new image drops. If components are missing or the image changes between known development
  and release kinds, it refuses before staging and keeps the received archive. To accept those losses, run
  `pax-upgrade arm --allow-removals`, with `--reboot` before or after the option if wanted. Each option may appear
  once. Arm prints the same changes and names the consent when it succeeds. Path-only changes and unknown
  information are reported without asking for consent. Older installed versions without this check still arm
  without the option; the new image's installer does not show those losses until the upgrade is underway.
  Individual commit IDs do not tell you which component is newer. When both images carry order records from the
  same repository and branch, `arm` names any component that would go back and refuses before staging. It also
  refuses inconsistent records, such as two revisions sharing the same position on one branch. A missing or
  incomparable record is reported as unknown, not as a downgrade. `--allow-removals` cannot waive a downgrade,
  an older image, unreadable or damaged inputs, space checks, or any other refusal. Arm also protects `/bin/pxg`
  and its recovery copy, and will not arm while the package client is on trial; start the installed system to
  finish the trial first. To roll back on purpose, use the stick: it names the changes before asking you to
  confirm. After the checks, `arm` moves the archive
  into `/var/lib/pax-upgrade/`, verifies it again, puts its kernel on the EFI partition and makes `PAX: upgrade from
  the staged image` Limine's default for the next boot, with a five-second menu.
  On an EFI-space refusal, the received archive stays where it was and nothing is written to the EFI partition.
  No installed file is replaced, removed or created, but reading the running system may update access times.
- The next boot reads the archive from the root, checks its sha256, and upgrades the installed system from it exactly
  as the stick's upgrade entry does (`pax-install --upgrade`: your files kept, a new version beside each one you
  changed as `.pax-new`, `/home` and `/root` never touched), with the arm as the confirmation. Then it reboots into the
  upgraded system, which comes back on the network as before and removes the staged files at its first boot.
- `status` needs no root: what you received, and the last lines of `/var/log/pax-upgrade.log` (armed, applying,
  upgraded, refused, stopped, not applied, and why).
- `sudo -k -S pax-upgrade disarm` takes the arm back before the reboot; `sudo -k -S pax-upgrade clean` removes a
  staged archive that is no longer wanted.
- **For a command over ssh, `sudo -k -S`, the password on standard input.** A command with no terminal has none
  for a bare `sudo` to ask on, so it says so and stops; `-k` keeps the password from being remembered for the next
  command. In an `ssh` session with a terminal a bare `sudo` asks there ("Logging in to PAX over ssh" above).

**When it does not come back.** First wait: the staged boot is tried twice at most. A staged kernel that cannot read
or check the archive, or a third try, boots the installed system instead; it puts Limine's configuration back,
writes why to the log, and reboots into its own kernel, so `pax-upgrade status` says what happened. If the screen
stops instead, go to the console:

- Limine shows `PANIC` and `Press a key to return to menu.`, or the staged kernel stops on a panic. **A kernel panic
  in the staged boot halts the machine: nothing restarts it, and a person must choose the installed entry at the
  console or boot the stick.** Press a key, or power the machine off and on, and in Limine's menu choose the installed
  entry, `PAX ext3`, `PAX ext4` or `PAX ext2 developer preview`, with the arrow keys and Enter. The installed system sees that it booted while armed, disarms and says so
  (or log in and run `sudo pax-upgrade disarm`). Each power cycle into the staged entry counts as a try, so after two
  the installed system boots by itself.
- The screen says `PAX is finishing an upgrade of this machine`: the upgrade was decided and is being carried out
  ("What an upgrade does, and when it stops" above). Leave it, or answer what it asks.

### The network at the console

The console kernel every image boots brings its network up before the first program: a virtio network device, or
one of Intel's gigabit controllers (QEMU's `-device igb`, the I225-V and I226), and over it ARP, IPv4, ICMP, UDP and
TCP. With no device the console still has 127.0.0.1. The image's `/etc/pax-net` (on an installed system, the copy
on its own disk) says how the address is taken; the release and dev images ship `dhcp wait=10`:

```
dhcp [wait=<1-600>]                                          # a lease; wait at most that long for it (30 s without)
static <a.b.c.d>/<prefix> [gateway <a.b.c.d>] [dns <a.b.c.d>]...   # this address, up to three DNS servers
```

Without the file the address is 10.0.2.15/24, gateway 10.0.2.2 (QEMU's user network). The lease or the static
address is on the console before the prompt (`dhcp: … bound …`, or `net: static …`), with the router's answer to
the kernel's echo, and `/var/lib/dhcp/pax.lease` and `/etc/resolv.conf` say the same to any program; a program's
resolver reads them (and `/etc/hosts` first), so den, burrow and a program built on the box reach a host by name.
A missing or silent network never stops the boot: the console waits for the first lease at most `wait` seconds, not
at all when the cable has no link (the client goes on asking), and an Intel controller's own start at most 12 s; one
line, `net: the console waited <w> ms for the network (bound <b> ms: …)`, says how long it took and the bound it held.
Under `quiet` (every shipped image boots with it) a renewal prints nothing. `nonet` on the kernel command line
starts no device at all. To try it under QEMU, give the ISO a NIC:

```sh
tools/qemu-run --firmware uefi pax.iso -- -netdev user,id=n0 -device igb,netdev=n0
```

## The kernel's log

The kernel writes a line for what it does and for what happens to programs: a device found, a lease taken, a
program ended by a signal (`user: yes pid 41 killed: SIGPIPE, a write to a pipe with no reader after 3 runs`).
Every line goes to the serial port as it always has, and into a ring of 128 KiB in memory, each with a level
(syslog's: 0 emerg to 7 debug) and its time since boot. The newest lines push out the oldest, and the ring starts
empty at every boot (the boot's own console is kept apart: [When a boot goes black](#the-live-usb-stick)).

- **`dmesg`** prints the ring, one line a record: `[   12.340124] user: yes pid 41 killed: SIGPIPE, …`. `dmesg -w`
  waits for new lines, `-l warn,err` keeps those levels, `-r` shows each line's `<level>`, `-c` clears after
  printing and `-C` clears. The log is root's to read while `/proc/sys/kernel/dmesg_restrict` is 1, as it is at
  boot: `sudo dmesg`. Anyone else is told `dmesg: read kernel buffer failed: Operation not permitted`, as a
  distribution's dmesg says it.
- **Programs** read the same records from `/dev/kmsg` (one record a read, `PRI,SEQ,USEC,-;TEXT`) and `syslog(2)`,
  as on Linux, and root may add one: `echo '<4>a warning' | sudo tee /dev/kmsg`.
- **What reaches the screen.** While a session owns the console, kernel messages never draw over its prompt or
  applications. They still go to the serial port and the ring. A fatal kernel error takes a clean screen for its
  own report. Ownership begins when the console becomes a session’s controlling terminal and ends when that
  session gives it up. A desktop or a change of foreground job does not release the terminal.
- **Without an owner**, the console level decides which messages appear. `quiet` selects warnings and worse when
  the first program starts. `loglevel=N` selects the level at boot; `sudo dmesg -n 8` selects every level and
  `/proc/sys/kernel/printk` shows the setting. None of these makes a message overwrite an owned screen.
- **USB interface refusals.** When another pointer is already working, a refused pointer interface is
  information, level 6: `sudo dmesg` keeps the unchanged reason without drawing over a quiet console login.
  With no working pointer, the refusal is an error, level 3; device enumeration failures are errors too.
  `tests/mpx6-usb --topology refusal` checks a nested composite HID fixture, the framebuffer prompt and
  `sudo dmesg`, including removal of the last working pointer. The physical device’s descriptors are not
  inferred from that synthetic fixture.

`tests/mpx5-kmsg` holds `/dev/kmsg` and `syslog(2)` to a real Linux's answers for the same probe, root and user;
`tests/mpx5-burrowd` B40-B43 hold the installed shape: a pipeline's SIGPIPE over ssh leaves the console's screen
as it was, root's `dmesg` shows the line with its time, pax's `dmesg` is refused, and a warning written over ssh leaves the prompt intact.

## The system's logs

The kernel's log survives a reboot, and every login is recorded. Four commands answer "what happened on
this machine, and when":

```sh
sudo dmesg                       # this boot's kernel lines, from memory (dmesg -w to follow)
sudo less /var/log/kern.log      # every boot's kernel lines, kept on disk (and kern.log.1 to .4)
last                             # who logged in, from where, and how each session ended
sudo lastb                       # refused logins
```

- **`/var/log/kern.log`** (root's, mode 0600) is written by `logd`, which the boot hook
  `/etc/pax-boot.d/logd` starts before the first login prompt and starts again a second after it ends. It
  reads `/dev/kmsg` from the oldest record and appends one line a record: the wall time (UTC) when the clock
  is set, the time since boot as `dmesg` prints it, the facility and level as syslog names them, the record's
  sequence number, and its text:

  ```
  2026-11-15T19:44:26.120000Z [  812.340124] kern.info #2210 user: yes pid 412 killed: SIGPIPE, a write to a pipe with no reader after 3 runs
  ```

  Each boot starts with a line naming it (`== boot N started TIME`), and that line says so when the boot
  before it ended without logd's own end line: a power cut, a reset or a panic. A clean end (`reboot`,
  `poweroff`, `exit` at the console) is logd's last line, `== end of boot …`. logd keeps its place in
  `kern.log` itself, so a restart writes no line twice; records the ring dropped before logd read them (the
  ring holds 128 KiB) are counted in one line, `logd: N records lost (sequence A to B)`, never skipped
  silently. A line is on the disk at most a second after the kernel wrote it, so a power cut loses at most
  the last second. What the kernel says after the end's SIGTERM (the volumes' last lines) and a panic's lines
  are not in `kern.log`: the serial port has them, and the next boot's `/var/log/boot.log` keeps the previous
  boot's console.
- **The login records** are utmp(5)'s, the files `last`, `lastb` and `who` read on Linux: `/var/run/utmp`
  (who is on now), `/var/log/wtmp` (every login, logout, boot and shutdown) and `/var/log/btmp` (refused
  logins, root's, mode 0600). `login` writes a session's start at the console and each refused try (the
  name typed, or `UNKNOWN` for a name no account has, so a password typed as a name is never kept); burrowd
  writes an ssh session with a terminal, its end and a refused password; pid 1 writes each boot, and logd
  each clean shutdown. `last` prints them as util-linux's `last` does, newest first: a logout's time, `crash`
  when the machine booted again first, `down` when it was shut down first, `still logged in`. `last -e`, PAX's
  own, adds how each session ended: `logout`, `dropped` (the connection went), `down` or `crash`. The client's
  address of an ssh login is not yet known on PAX, so its host column is empty, and a boot's record has
  the kernel release from `uname -r`. boreutils' `who` and `users` read
  utmp on Linux alone for now, so they do not answer on PAX yet; `last` shows who is still logged in.
- **Nothing in `/var/log` grows without bound.** `kern.log` is rotated at 1 MiB with four kept
  (`kern.log.1` to `kern.log.4`); logd holds `wtmp`, `btmp`, `sudo.log` and `burrowd.log` to 1 MiB and
  `pax-upgrade.log` to 256 KiB, each with one `.1` kept; `boot.log` is rotated by its own writer at 256 KiB
  with four kept, and `boot.summary` keeps its last 100 lines. All of `/var/log` stays under about 16 MiB.

`tests/mpx6-logs` boots an installed-shaped PAX eight times on one log volume and holds all of it: a kernel
line after a reboot, logd killed and started again, the ring wrapped while logd was held, five power cuts,
the login records of the console and of ssh, and every cap; PAX's `last` and `lastb` are held byte for byte
to util-linux's on the same files.

## Seeing the screen

The harness boots headless. To see PAX's screen, give QEMU a window; on macOS (Homebrew's QEMU, TCG):

```sh
qemu-system-x86_64 -machine q35 -cpu max -m 256M -display cocoa \
    -serial file:serial.log -nic none -no-reboot -cdrom IMAGE.iso
```

(`-display gtk` or `-display sdl` on Linux, where `-accel kvm` makes it fast.) Limine hands PAX its framebuffer, PAX
draws the console there from its first line, and the window's keyboard is the PS/2 keyboard the console reads, so a
shell image is typed into from the window while COM1 still gets every byte. With `-display none` the screen is drawn
where nobody sees it; `-vga none` (`tools/qemu-run --no-screen`) boots a machine with no display at all.

On a machine with a screen, `/dev/tty1` opens the boot console. `pax.vts=N` on the kernel command line sets how
many text terminals have names (six by default). Opening another, such as `/dev/tty2`, creates a separate text
screen, input queue, terminal settings and foreground group. Root can use it as a controlling terminal. Cursor
queries work there, and its output never goes to COM1. Ctrl+Alt+F2, or Alt+F2 between text terminals, puts it on the
screen with the keyboard and the mouse; F1 goes back, and so does the end of its session. A number nobody has open
changes nothing, and nor do the keys while a program holds the display. No terminal has a login of its own yet. Closing an idle line releases its memory; ending its controlling session also retires
any old open descriptors. Listing the names costs no additional text screens.

The framebuffer uses the firmware's width, height, row pitch and RGB masks. It draws before the allocator starts, even
without COM1. Spleen's 8×16 glyphs give 160×50 cells at 1280×800 and 320×90 at 2560×1440; above 2560 pixels wide
they are doubled, giving 240×67 cells at 3840×2160 (the grid is at most 320×128). Its cell grid in RAM is the screen's
shadow. Where reading the framebuffer is slow (a GPU's write-combining mapping: such reads are the slowest thing a user
would see), a scroll redraws only the cells that changed and never reads it; where reading is cheap (an emulator's
framebuffer is host memory) it copies the framebuffer onto itself. The screen times framebuffer reads against writes
once, when it attaches, to choose, and the boot line names the way and why.

The screen draws only what changes, and a program's write once (px129). It keeps a second grid of what each cell of
the framebuffer shows; a write updates the cell grid in RAM, and when the write ends each cell that now differs from
what it shows is drawn, a run of neighbouring cells a pixel row at a time. So a program that rewrites its whole screen
for one keypress draws only the cells that changed, a clear followed by a repaint draws the screen once, ten lines
scrolled in one write draw the final screen once, and the cursor is drawn where the write left it. What the screen
shows after each write is unchanged. `user/elf/conspeed.c` measures it at any terminal (`tools/mkconspeed` builds it):
one command prints how long a full screen, colours, a scroll, a clear and the recorded frames of yew and cub take to
draw; `tests/mpx3-conspeed` holds those figures to rows at 2560×1440.
The console supports:

- 24-bit colour: `38;2`/`48;2` and xterm's 256 colours drawn exactly, every program started with
  `COLORTERM=truecolor`; over a 24-bit colour, italic keeps it, dim draws it at two thirds and underline keeps it
  and draws an underline; the Linux VT's renditions for dim, italic and underline over the sixteen colours,
  `OSC P` and `OSC R` for the sixteen-colour palette, sixteen CSI parameters, scroll margins, character and line
  insertion and deletion;
- 690 glyphs: every braille pattern, the block elements, the code points the wolf games use and (px125) the whole
  box-drawing block, the four arrows U+2190-U+2193 and the powerline separators U+E0A0-U+E0A2 and U+E0B0-U+E0B3
  (`font/extent.txt`); anything else above U+00FF is `?`. Every code point takes one cell, a wide or combining
  character too;
- the keypad's navigation with NumLock off and digits with it on, decimal entry with Alt and hexadecimal with AltGr;
- Ctrl with a letter or one of `@[\]^_` types its control character, and (px125) Ctrl-Space NUL, as xterm sends it:
  a terminal multiplexer's usual prefix key;
- USB keyboards over xHCI, directly or behind hubs, sharing the PS/2 keyboard's mapping; unplugging one releases its
  held keys, and a replacement can be attached while the system runs. Held keys begin repeating after 500 ms,
  matching the usual PS/2 initial delay, then repeat every 33 ms (about 30 times a second); a brief press acts once.
- (px120) Devices plugged in after boot on any controller, however long the system has run on memory above 4 GiB:
  mice, keyboards and composite devices (a mouse with keyboard and vendor interfaces, say); each unplug gives its
  device record and slot back, so plugging and unplugging never runs out; a device that cannot be taken (no slot
  left) is named on one `xhci N:` line a plug, never again until its port changes.
- USB mice and tablets over xHCI, several at once, beside a keyboard or on the same device as one: motion, buttons 1
  to 5 and the wheel, relative or absolute, read by the device's report descriptor (or the boot protocol's three
  bytes when it cannot be read); unplugging one releases its buttons. Their events go into a bounded queue for each
  reader, which never drops a button press or release while it can merge motion instead; `/dev/mouse0` shows it
  as fixed 32-byte records (`notes/px109-the-mouse.md`, "The record"). (px117) The console draws a pointer, an
  arrow over a cell, from the first motion, and types xterm's SGR reports (`CSI ? 1006 h`) with normal tracking
  (`1000`: clicks and the wheel), button-event tracking (`1002`: held-button motion too), or all-motion tracking
  (`1003`: buttonless motion too), including Shift, Alt and Ctrl, for the program that set the modes,
  while it is in the foreground; the modes end with it. Tracking 9 (X10) and encodings other than SGR type no
  reports. Alt+left-click adds 8 to the button code; both Alt keys are recognized. Neither Super-click nor the
  kitty keyboard protocol is supported; Super is not aliased to Alt or Ctrl.
  Either Alt with the dedicated Left/Right arrows gives applications `ESC [ 1 ; 3 D` / `ESC [ 1 ; 3 C`;
  Up/Down uses the same prefix with `A` / `B`. Ctrl+Alt+Up/Down gives `ESC [ 1 ; 7 A` / `ESC [ 1 ; 7 B`.
  These encodings work on PS/2 and USB; AltGr's printable symbols and keypad character entry are unchanged.
  Either Shift with Tab gives back-tab, `ESC [ Z`; plain Tab remains byte 09. PAX has no VT switch behind
  the arrow chords. Alt with a function key remains silent.
- `/dev/keys0` (root's, read only) is the key event device a display server will read: every press and release on
  each PS/2 and USB keyboard as a 32-byte record with the key's USB HID usage, the modifiers (both Super keys too) and
  the time on CLOCK_MONOTONIC, no keymap and no repeat (`tests/mpx6-display` states the record). It gives its records
  to the program that holds the display and is silent at any other time, so what is typed at the console never enters
  its queues.
- `/dev/display0` (root's) is the screen for a display server. A positional read says what it is: its size in pixels and
  millimetres, the bytes from one row to the next (never worked out from the width: 16384 for 2560 pixels on one
  machine), the pixel's layout, the monitor's name. Writing a HOLD record gives one program the screen, the keys and the
  mouse; that program then maps the pixels and says PRESENT after drawing. The console goes on underneath, and the
  serial terminal with it. The screen, keys and mouse come back by themselves however that program ends: a release,
  a close, an exit, a crash, an exec, SIGKILL, a kernel panic or the machine's end. **Ctrl+Alt+Backspace** takes them
  back from a program that hangs, and kills it. `tests/mpx6-display` states every record and answer.
- After a password login on the installed console, a foreground job can open `/dev/display0` for reading and
  writing and `/dev/keys0` and `/dev/mouse0` for reading. The three nodes stay root's, mode 0600. The kernel
  checks the controlling console, login session, account and foreground group again at HOLD. An SSH command,
  a separate pseudo-terminal or a forced login does not qualify, even for the same account. COM1 and the
  local keyboard belong to the same console. A descriptor passed to another program gives it no such right.
- The display server can query the devices and start waiting before HOLD. Only the holder sees raw input.
  Moving another job into the foreground does not interrupt the hold. Losing the controlling console or
  logging out gives it back, even if the holder ignores hangup. So does a second login run by root in the same
  session: the devices are then the new account's. A program that took the screen as root loses it once none of
  its real, effective and saved user IDs is root's; setting only the effective one aside keeps it, and refuses
  its requests until root's is back.
- An account is trusted with its own processes. A debugger of the same account, from an SSH login too, can attach
  to the console's programs, act through them and read what they were given, keystrokes included. The screen's
  pixels are refused to every debugger. A screen whose rows are longer than its picture keeps the bytes between
  them from one holder to the next, so a program should not write there what others must not read.
- `tests/mpx5-init --rows seat` checks the
  handover and recovery. `tests/mpx5-burrowd` compares the console job with an SSH command by the same user.
- `usbraw` on the kernel's command line logs each pointer's descriptors and every report's bytes; `hidboot` reads
  every boot mouse by the boot protocol.

Blink attributes are recorded but drawn steadily, and `DECSCUSR` is consumed without changing the cursor's shape, as
on the measured Linux VT.

`tools/qemu-run` accepts `--usb-irq=msi|intx`, `--no-hpet`, `--no-pit`, `--no-serial`, `--high-bar` (UEFI: OVMF's
64-bit window, so 64-bit BARs land above 4 GiB) and `--display-mode=3840x2160`; `PAX_USB_IRQ`, `PAX_NO_HPET=1`,
`PAX_NO_PIT=1` and `PAX_HIGH_BAR=1` say the same for every boot of a suite. A display mode also needs the matching
`resolution:` in the image's Limine configuration. Explicit interrupt tests use `nec-usb-xhci` on QEMU 8.2, whose
`qemu-xhci` lacks MSI configuration properties; QEMU 11.1 uses `qemu-xhci`. Neither substitutes a claim about a
physical controller. With no COM1 the kernel keeps its transcript in memory (64 KiB), which `tools/usb-session
--no-serial` reads back through QEMU's monitor.

## Friendly shell editing

Pelt adds opt-in suggestions, syntax colours, abbreviations, history events and extra editing keys. At the prompt:

```sh
set -o friendly -o suggest -o histsearch
```

1. Type `echo prefix_suffix`, then `echo prefix`: the history suffix appears. Enter runs only what you typed; Right
   accepts the suggestion.
2. `abbr add hi 'echo hello'`, then type `hi` and Space.
3. `!!` repeats the previous command, `!$` recalls its last word, and Alt-. inserts the last argument while editing.

Scripts keep POSIX behaviour, and `set +o friendly` turns the additions off. Suggestions default to bright black
(SGR 90); `PELT_COLORS='command=green:shadow=brblack+dim'` dims them and colours resolving commands green. The
framebuffer console reports its current grid; a serial-only console starts with an unknown (0×0) size.

## The dev image

The dev variant adds to the base image, which it leaves unchanged:

| Addition | Where | Notes |
|---|---|---|
| a musl-static `wolf` | `/usr/lib/wolf/wolf`, with `/usr/bin/wolf` a link to it | the v0.2.39 tag built unpatched, so it says the release's own line (static musl programs read their arguments since v0.2.36, wolf-lang#962) |
| the compiler's paired standard library | `/usr/share/wolf/compiler-std`, and `/usr/lib/wolf/std` a link to it | the tag's own, `2411d868`; lupin's stays at `/usr/share/wolf/std`. wolf finds it beside its own file, so `wolf build` needs no `WOLF_STD` in any shell; the shell's `WOLF_STD` names the same tree |
| a static `ld.lld` 18.1.8 and a link-only `cc` | `/usr/bin` | lld is built from LLVM's release tarball with zlib and zstd (`notes/px80/build-lld.sh`); `tools/mkcc` builds cc from `notes/px60/cc.rs`; cc is not a C or assembly compiler |
| musl's binary CRT and libc inputs | | recorded in `user/wolf-link.sums` |
| scent as `grep`, with its fixture | `/usr/share/scent` | `cd /usr/share/scent; grep -n -C1 cat words.txt` |
| clef, the assembler in wolf (opt-in, `tools/mkdev --clef DIR`) | `/usr/bin/clef` | `clef --64 -o x.o x.S`, `clef --expand x.S` |
| ligature, the linker in wolf (an opt-in beside lld) | `/usr/lib/wolf/ligature`, with `/usr/bin/ligature` a link to it | `export WOLF_LD=/usr/bin/ligature`, then `wolf build` as below; beside wolf, it is wolf's own default linker from wolf 0.2.46 |

At the dev console, write a program in your home directory and use:

```sh
wolf fmt hello.lu
wolf fmt --check hello.lu
wolf conform-run --json --phase=typecheck hello.lu
wolf conform-run --json --checked hello.lu
wolf build hello.lu
./hello
```

Three things px65 measured at 0.2.35 (not measured again since): there is no `wolf check` command; `wolf run --checked` is a native build, not the
checked machine, and needs the native link step; and `--release` still needs an external clang, which the image does
not carry. `wolf build --no-cache --emit=obj hello.lu -o hello.o` emits a native object with no linker. The dev ISO is
tested with 2 GiB of RAM. `tests/mpx5-wolf` holds root and `pax` sessions byte for byte to the same binaries on Linux
and checks independent command and verdict witnesses, so agreement on a broken compiler cannot pass; its fast CI root
omits the link bundle on purpose and checks the missing-tool errors.

**Linking with ligature.** `wolf build` links through `/usr/bin/ld.lld` by default, and wolf 0.2.39 and later
say so on every build (`wolf build: note: linking through /usr/bin/ld.lld found on PATH …`). ligature, the linker
written in wolf, is on the dev image beside it. To link with ligature, set `WOLF_LD`. Setting it also silences
the note:

```sh
export WOLF_LD=/usr/bin/ligature    # every wolf build in this shell links with ligature
wolf build hello.lu && ./hello
WOLF_LD=cc wolf build hello.lu      # this one build with lld again (the image's cc runs ld.lld)
```

A program ligature links behaves as lld's link of it does. ligature's link is deterministic: the same inputs
give the same bytes. A link records no provenance unless asked: `-Wl,--provenance=sidecar` writes the byte-and-patch
manifest beside the program, as `OUTPUT.provenance`, and `-Wl,--provenance=embed` keeps it in the program. Every
program names its linker in `.comment` (`Linker: ligature 0.1.0`). Measured at ligature `8594073c`, the pin before
this one, which wrote the manifest on every link, on the 2 GiB guest the dev image is tested with, from the kernel's
own `wait4` usage:

- **Memory.** A link by ligature peaks at about 175 MiB for hello and 235 MiB for den (about 38,000 lines), the
  largest program the image's compiler builds on the live image. lld's peak is 123 to 143 MiB. Both link pelt and
  den on that guest.
- **Time.** A link takes ligature 2.2 to 2.8 s, where lld takes under a tenth of a second.

At this pin, with no provenance, hello's link is about five times faster. On 6.9's dev image under KVM (one vCPU,
the link line captured from the image's own `wolf build`, the least of seven links), ligature takes 0.26 s at 2048
and at 4096 MiB, where ligature `8594073c` takes 1.38 s and lld 0.07 to 0.08 s. It peaks at 96 MiB, below lld's
131 MiB. The stable layout's line from wolf (`--sort-section=name` and one ordering script) costs nothing
measurable: 0.25 to 0.26 s. Each form's seven links gave the same bytes, and every program ran the same. pelt and den
were not measured at this pin.

If ligature fails, `wolf build` fails naming the linker and no program is written. Nothing falls back to lld: run
the build again with `WOLF_LD=cc`. lld stays the default. `tests/distribution-ligature` holds the image to both
linkers: every row links with each linker, runs the program, and measures the link.

`wolf lsp`, the compiler's language server, runs on PAX unchanged: it speaks the Language Server Protocol on its
standard input and output, so an editor starts it as a child on pipes. `tests/mpx5-lsp` starts it that way from a
client of its own (`user/elf/lspc.c`, C with no libc: three pipes and an exec-status pipe, `fork`, `setpgid`, one
`poll` over the terminal, the pipes and a SIGCHLD self-pipe) and types a session: `initialize`, a file with a type
error opened (its E0401 published), an unsaved edit that fixes it (the diagnostics cleared after the server's 100 ms
debounce), `shutdown` and `exit`, status 0; and a server made to hang, killed by its process group after 3 s. Every
frame, both ways, is byte-identical to the same client and server on Linux, as root and as `pax`. PAX's monotonic
clock advances with its 100 Hz tick, so a program's own timings there read in steps of 10 ms
([#299](https://github.com/wolffe-lang/pax/issues/299)).

## Disks and rescue

AHCI uses one polled command slot per disk, with reads and writes up to 128 KiB and explicit cache flushes.
Logical sectors must be 512 bytes; 512e disks report their physical sector size through the block ioctls.
Disk names follow controller and port order, not identity: adding a disk on a lower port can rename later disks.
AHCI and NVMe expose hardware model and serial strings under `/sys/block/<disk>/device/`; internal spaces in serials
are preserved. A SATA disk's `model` is its whole ATA model, where Linux shows the first 16 characters (its SCSI
product field). The boot log prints each SATA controller and each disk's port, model, serial, capacity and sector sizes.
AHCI's waits run on the firmware's clock (the HPET, else the ACPI PM timer, else the 8254 PIT), so a gated PIT no
longer stops them; only where none of the three advances is each AHCI controller refused by name, the boot going on
without its disks.
No SATA hotplug, NCQ or interrupt-driven completion is implemented.

The disk tools are built as static Linux executables and run unchanged on PAX:

| Tool | Role | Compared with |
|---|---|---|
| `paxpart` | Read and verify GPT or MBR, including EBR logical partitions; preview GPT changes | sgdisk, sfdisk |
| `paxgpt` | Write a GPT | sgdisk, sfdisk |
| `paxfat` | Write FAT32 and VFAT | dosfstools, mtools |
| `paxext2` | Write an ext2 tree, add an ext3 journal with `--journal`, or format the journalled ext4 profile with `--ext4-root` | e2fsprogs |

`paxext2` formats volumes through 16 TiB less one 4 KiB block, with fully initialized inode tables and sparse
superblock backups. Its large-volume inode density follows Linux's defaults. File data beyond 2 TiB is written and
read back through virtio, NVMe and AHCI, with the same bytes read by a Linux guest.

The formatter tests compare output with the host's, then build a second disk entirely on PAX through its `/dev/vdb`
node and boot it alone under SeaBIOS and OVMF. Limine's pinned installer is linked statically with no source change,
and its Linux and PAX runs write identical bytes. See `docs/BOOT.md`, "Writing a disk on PAX".

Run `mount` to list the current mounts. As root, use `mount /dev/vdb1 /mnt` or `mount LABEL=work /mnt`
and `umount /mnt` before removing the disk. You can plug in USB storage after boot. Look for its new
name in `/proc/partitions`; PAX does not mount it for you. See
[Mounting a disk](docs/BOOT.md#mounting-a-disk) for the supported options and the limits on USB disks.

PAX keeps **four USB storage records per boot**. A boot stick counts, and unplugging a disk does not
free its record. This keeps old handles and pending writes separate from a replacement, even if you
plug the same disk back in. After four recorded arrivals, the next one prints
`no room for another USB disk until restart`. The limit does not apply to keyboards or mice.

`paxpart` ships as `/bin/paxpart` in `pax-disktools` on the install medium and is copied to fresh installations.
Use `paxpart list`, `dump`, or `verify` on an existing raw image or an identified whole disk, not a partition node.
These commands need no network and never write or repair the table. See [Inspecting a partition table](docs/BOOT.md#inspecting-a-partition-table).
For a standard GPT, `paxpart plan /dev/vdb --dry-run --whole` previews the default installation layout.
It cannot apply the plan or tell you whether your files fit. The installer itself still uses `paxgpt`, `paxfat`,
`paxext2`, and Limine.

`tools/mkfsck` builds `fsck.ext2` in wolf for Linux and PAX. It checks inodes, blocks, directories, connectivity,
references and allocation summaries; repairs counts, bitmaps, links, orphans and duplicate data blocks; and replays
supported ext3 journals. A separate rescue archive repairs an unmounted `/dev/vda2` without Linux. Unsupported formats
and ambiguous damage are refused, never marked clean, and a mounted volume is never repaired. It checks every block
count ext2 and ext3 can name. It keeps one bit per block and three bytes per inode in groups that have inode state
(about 32 MiB for a 1 TB root with 100 such groups). It reads journals up to 1 GiB and refuses more than
1,073,741,824 inodes or 1,048,576 groups by name. See `docs/BOOT.md`,
"Checking a volume from rescue".

### `rename` and `renameat2`: what is promised

`rename(2)` (82), `renameat(2)` (264) and `renameat2(2)` (316, with no flag or RENAME_NOREPLACE) move a name of a file or
of a directory. With RENAME_NOREPLACE a taken new name answers EEXIST and nothing changes; the look and the move are one
step, so of two programs that ask for one free name only one gets it. RENAME_EXCHANGE, RENAME_WHITEOUT and unknown flags
answer EINVAL. Between two file systems the answer is EXDEV.

| File system | Rename | If the power is cut while a program renames |
|---|---|---|
| ext3, and ext4 with a journal | as above | once the journal has been replayed (by PAX as it mounts, or by `e2fsck`) each file or folder has exactly one of its names |
| ext2, and any volume without a journal | as above | nothing is promised: a move between directories can leave two names or none; `e2fsck` repairs the volume |
| the tree in memory, and each `tmpfs` | as above | nothing in memory is kept |
| `/dev`, `/dev/pts`, `/proc`, `/sys` | nothing is renamed: EEXIST for a taken name with RENAME_NOREPLACE, else EXDEV | |
| FAT and other types | the kernel does not mount them (`mount(2)` answers ENODEV) | |

A rename that has returned is not yet on the disk: `fsync(2)`, `syncfs(2)` or `sync(2)` put it there. The power-cut rows
kill the machine under QEMU, where what the disk was given stays in the order it was given; a disk that reorders writes it
has not been told to flush is not covered by them.

## Tests

Every suite is a script under `tests/` that builds images, boots them under QEMU and asserts the serial log, the exit
status and, where the behaviour is Linux's, the same session on a real Linux. Each runs as
`PAX_WOLF=$(tools/fetch-wolf) tests/NAME`; `--images DIR` boots images built elsewhere (a KVM host, a Mac under TCG),
and `--tier native --firmware bios` picks one leg.

| Group | Suites | What they hold |
|---|---|---|
| The harness's own proofs | `proof`, `expect-serial-selftest`, `paxtcp-selftest`, `lobo-session-selftest`, `gdb-attach`, `ci-plan`, `fetch-retry-selftest`, `fetch-busybox-selftest`, `apt-update-selftest`, `ci-packages-selftest`, `ci-packages-pinned`, `ci-packages-wiring`, `ci-pins`, `mpx2-interrupts.d/selftest`, `usb-session-selftest`, `pipe-shape-selftest`, `upgrade-screen-selftest`, `census`, `kernel-as`, `mkw` | that the harness can fail, that CI's plan covers the change, every syscall by name, both assemblers' identical kernels, the first wolf kernel |
| The kernel's core | `mpx1`, `mpx2-frames`, `mpx2-paging`, `mpx2-interrupts`, `mpx2-sched`, `mpx2-heap`, `mpx6-latency` | first light, the frame allocator, paging, named panics and the timer, threads, the heap: read back through QEMU's monitor; how long a system call keeps interrupts off (`/proc/pax-latency`, with `latency` on the command line) and how late a sleeper, a loopback echo and a host's pings run beside long calls, against Linux in a virtual machine of the same shape |
| Programs and the console | `mpx3-user`, `mpx3-loader`, `mpx3-boreutils`, `mpx3-console`, `mpx3-shell`, `mpx3-screen`, `mpx3-conspeed`, `mpx3-threads`, `mpx3-tree`, `mpx3-maps`, `mpx3-args`, `mpx3-speaker`, `mpx3-sound`, `mpx3-orchestra` | ring 3, the ELF loader, boreutils and pelt against the same binaries on Linux, screendumps against the reference renderer, no framebuffer read under a QEMU read watchpoint, the console's drawing cost at 2560×1440 as ratios on one boot (its table read off the screen), the kernel's own identity line, threads and signals, the writable tree, mappings, sound captures |
| The network | `mpx4-net`, `mpx4-udp`, `mpx4-tcp`, `mpx4-ready`, `mpx4-unix`, `mpx4-session`, `mpx4-lobo`, `mpx4-dhcp`, `mpx4-igb`, `mpx4-console-net`, `mpx4-console-push`, `mpx5-burrowd` | captures rebuilt byte by byte, the witnesses against `tools/net-peer` and QEMU's user network (root for the Linux side), `poll` and `epoll`, Unix sockets, lobo serving; the DHCP client against QEMU's server and dnsmasq on a tap (root, dnsmasq), the tick clock held to the clock over the lease, and the UDP and TCP rows again on QEMU's 82576; the console's network: a lease on igb and virtio-net, a static address, no device, no link, a server that never answers, a quiet renewal, and den's clone over https from den's own fixture (git and OpenSSL as black boxes); den pushing from the console over https and through burrow over ssh to fixtures that answer as github.com, names through a DNS server of the suite's own, the resolver's datagram calls against Linux, a scrubbed transcript proven on fake secrets (root, sshd, mke2fs); burrowd started at boot and reached from a LAN on a tap, held to OpenSSH's sshd on Linux: commands by key and by password, the refusals, git through den, a restart, the host key kept across a reboot, the stick's shape on loopback alone (root, dnsmasq, sshd) |
| Users and the shipped programs | `mpx5-users`, `mpx5-accounts`, `mpx5-jobs`, `mpx5-pty`, `mpx5-kmsg`, `mpx5-forks`, `mpx5-rates`, `mpx6-vm`, `mpx5-pelt`, `mpx5-bore`, `mpx5-scent`, `mpx5-den`, `mpx5-lope`, `mpx5-aspen`, `mpx5-lupin`, `mpx5-yew`, `mpx5-wolf`, `mpx5-lsp`, `mpx5-clef`, `mpx5-screen` | every rule as root and as `pax`, job control typed byte for byte, the kernel's log through `/dev/kmsg` and `syslog(2)` against Linux's, static musl programs that fork and ask `getrusage`, the rates a clone leans on against the host's Linux, what a fork, an exec and anonymous memory cost in frames and faults beside the host's Linux, each program's typed session against the same binary in a container, the language server's frames both ways |
| Disks | `mpx6-blk`, `mpx6-ext2`, `mpx6-part`, `mpx6-root`, `mpx6-journal`, `mpx6-nodes`, `mpx6-nvme`, `mpx6-ahci`, `mpx6-disktools`, `mpx6-fsck`, `mpx6-install`, `mpx6-games`, `mpx6-noreplace` | Linux 7.3.0 on QEMU with the same disks, e2fsprogs, the formatters' differentials, a power cut repaired, the installer (and what it tells a user who is not root), the games' frames cell for cell; a rename that refuses to replace, in memory and on ext2, ext3 and ext4, raced |
| USB | `mpx6-usb`, `mpx6-usbcheck`, `mpx6-pointer`, `mpx6-display`, `usb-tools`, `usb-stick`, `usb-linux-fetch` | xHCI, hubs, keyboard bytes and hotplug; two mice and a tablet through `/dev/mouse0`'s records (moves, each button, a drag, the wheel, a burst that fills the queue with no edge lost, unplug and replug, typing during motion), under KVM and TCG; (px117) the pointer drawn and erased cell-exact and never copied by a scroll, SGR reports of each button, drags, the wheel and the modifiers from the tablet and the mouse, none without a mode or for a mode not served, the modes' owner ending or in the background, reports and keys in order, a pty's program served by its master; (mpx6-display) every key of a USB and of a PS/2 keyboard through `/dev/keys0`'s records, one press and one release each, a held key, a chord, an unplug with a key down, a full queue, and no record from the shipped kernel, where nobody holds the display; (px120) hot-plug after the probe has churned memory past 4 GiB, on two controllers (INTx and MSI): mice, a keyboard and two composite HID devices played over usb-redir, 40 plugs and unplugs past the 32 records a controller keeps, two devices past them said once each; the stick's boot files, both firmwares, Linux mounting the ESP; the oracle's two pinned Ubuntu packages |
| A terminal multiplexer's needs | `mpx7-mux` | (px125) a server's plumbing held to Ubuntu 24.04 running the same static C and wolf-std programs as pid 1 on a pseudo-terminal: 32 ptys in one epoll loop, a 50 MB flood in order with the other panes answering, back-pressure, SIGWINCH through a pty inside a pty, the signal keys, a setsid daemon, Unix sockets (mode, owner, 16 clients, peer credentials, a stale file, descriptor passing), non-blocking I/O and the loop's timers, termios raw and after SIGKILL; what the console draws, answers and types for a client, read back cell by cell (the screen's operations, SGR, glyphs and widths, the cursor and the queries, keys, OSC and DCS), and a full repaint timed at 2560 x 1440 |
| Firmware and display | `mpx6-firmware` | independent tick-rate checks with and without the HPET and the PIT, the clock's answers to a reading behind the last, a torn read of the HPET and the rollovers of a 32-bit HPET and of the PM timer, the tick timed by the PM timer after a stall inside its calibration (with the PM timer beside the clock, without it, and standing still with it), the timer and scheduler suites on those machines, MSI and INTx keyboard sessions, both MSI layouts, BARs above 4 GiB, reset and S5, a padded pitch, serial-less early panic pixels at 1280×800 and 4K, a serial-less 4K session shaped like the target machine, the metal triage's boxes, fault screens and words, an NMI survived and a machine check named anywhere in the boot (`tests/mpx6-nmi`) |

Suites that need something of the host say so and stop: root for the Linux network side (`tools/linux-net`), docker or
podman for the throwaway containers (`tools/linux-tree`, e2fsprogs), KVM for speed. `tools/mkimage` is reproducible:
every date in an ISO is `SOURCE_DATE_EPOCH`, default the last commit's time, so one commit builds one digest.

`tests/distribution-warren IMAGE_DIRECTORY` runs warren's own console rows against a dev image that carries warren,
the terminal multiplexer in wolf. It fetches the rows from warren's repository at the commit the image's
`/etc/pax-release` names, and boots the image twice: BIOS with a USB keyboard, then UEFI with a PS/2 one. First it
checks the image's warren against the image's own release file and digests. It then runs those same bytes on the
host to replay what the console drew. A row that prints nothing fails. The suite needs KVM and the network.

## Continuous integration

- A pull request's push runs the suites its change can affect (`tools/ci-plan`, `tools/ci-tiers.map`) on one leg,
  native BIOS; a change to CI itself runs every suite on that leg, which is the merge gate's shape, so that run is
  `tier full` and adding the label afterwards starts no second run at the same head. A change to the kernel's core,
  the scheduler, the timer, or the interrupt or syscall entry runs every suite on every leg (`tier all`): a merge
  gated on `tier full` buys a `tier all` trunk push after it, so a pull request that takes one gate run is cheaper
  gated on all (about 2,700 Linux job-minutes against 860 + 2,700; the break-even is about 1.5 gate runs). A pull
  request that expects to iterate in CI dispatches `-f tier=full` for its runs before the last. A kernel change
  whose run includes the firmware suite runs that suite on the release legs too (its NMI rows depend on the release
  build's inlining).
- The `full-matrix` label runs every suite on the merge leg (`tier full`); the nightly and a dispatch run every suite on
  every compiler and firmware leg (`tier all`). Merging needs a green `tier full` or `tier all` run at the head.
  If the planner fails, is cancelled, or times out, the tier verdict fails as `tier not run`, not as a suite failure.
- Merges are fast-forwards, so a push to trunk runs nothing after a green `tier all` at its head and every leg
  otherwise, a green `tier full` included: twelve suites boot the native leg in a step of their own beside the
  plan's legs, so the legs a `tier full` run did not run cannot run alone, and the planner refuses any plan that
  leaves a suite's native leg out (tools/ci-plan's NATIVE_LEG). Trunk pushes share one
  queue: the running one finishes and only the newest waiting one runs after it. The nightly skips a head whose
  `tier all` is green already; the Sunday schedule runs every leg whatever the head has.
- `macos-run` is in no `tier full` run, so the merge gate waits for no macOS runner: a trunk push, the nightly, the
  Sunday run and a pull request whose paths choose the proof run it.
- Sixteen suites run under KVM on the hosted runners: mpx5-users, mpx5-users-ahci, mpx5-pelt, mpx5-jobs, mpx5-den,
  mpx6-staged, mpx4-ready, mpx6-disktools, mpx4-unix, mpx5-lupin, mpx5-slots, mpx5-trace, mpx6-bootlog,
  mpx4-console-net, mpx6-nvme and mpx4-tcp. Each was more than 10 % faster under KVM in two measured runs, about 18 %
  of a `tier full` run's runner-minutes together. Their jobs open `/dev/kvm` first (`tools/kvm-open`), and a boot that
  would fall back to TCG there is refused (`PAX_REQUIRE_KVM`). Every other suite runs on TCG, the suites with timing
  bounds stated on bare metal (`mpx6-firmware`, `mpx3-conspeed` and the `mpx6-latency` guard) included. The latency
  job also runs the pipe, Unix socket and pty round trips (L9) on KVM with the same kernels. A skipped or missing
  measurement fails this comparison. The Sunday run and a
  dispatch with `accel=tcg` run every suite on TCG, whose slower pace is where several timing defects were found. If
  the sixteen save under 10 % of a `tier full` run, or a KVM job goes red because of the runner rather than PAX, the
  list shrinks to the two users suites; under 5 %, it empties.
- Each measured suite job's time cap is at least twice its slowest green run of the same shape (tier, KVM or TCG),
  and the long jobs' caps are also at least 40 % above their measured stage timings. Where twice passes GitHub's 360-minute limit
  for a hosted job (pelt and the installer on every leg), the cap is that limit. The figures, their runs and the
  exceptions are in [CI budgets](tests/ci-budgets.d/README.md). The root-disk `chk-soak` has 1200 seconds for its 100,000 rounds.
- The plan job reports the elapsed time of its selftest step and fails if it exceeds 40 % of the job limit
  (6 of 15 minutes). A separate 7-minute step timeout stops a hang before the job's own timeout.
- Every tracked path is known to the planner (a rule in `tools/ci-tiers.map`, or a suite that reads it); a pull
  request that adds a path nothing knows is red in its plan job, where before it ran every leg on every push.
- The plan job checks the processor census (`tests/mpx6-cpus.d/source-census.sh`: every lock, interrupt-masking
  and TLB site of `kernel/**/*.lu` and `boot/*.S`) on every run, before it plans. Its rows are keyed by line, so a
  change that moves a line above a site fails there too; the failure line names the two commands that regenerate
  `inventory.json` and `protections.json`, whose diff the change then carries for review.
- A test is seen red before it is trusted: the break is planted in a commit and run of its own, then fixed.
- One known stall of the Linux reference shell ([#196](https://github.com/wolffe-lang/pax/issues/196),
  [pelt#98](https://github.com/wolffe-lang/pelt/issues/98)) gets one retry of its Linux leg only, with a warning that
  names the issue and the first log uploaded beside the retry; a second failure stays red, and nothing else a test
  decides is ever retried. The exception lives in `tools/ci-retry` and goes when the upstream fix is pinned.
- A source fetch is not a test: `tools/fetch-retry` tries a pinned `git fetch` again when the network dropped it (a
  reset, a failed connect, a timeout or a stalled transfer, an HTTP 5xx, 429 or 403), three attempts at most, 10 and
  then 30 seconds apart, the pinned commit checked after the fetch; an unknown revision or any other refusal (a 404, a
  401) stops at once. A 403 is tried again because every repository and archive the harness fetches is public, and the
  host's 403 has been passing: a second attempt fetched what the first was refused. In CI the fetches and downloads
  of our own repositories (`https://github.com/wolffe-lang/`) go as each job's own read-only token, handed to git and
  curl as a header, never on a command line or in the log, so they do not share the anonymous limit of the runners'
  addresses. curl does not send it on to the host a release's redirect names, the census's container is not given it,
  and the `nightly-red` job, whose token can write issues, empties it (`tests/ci-plan`'s P12). Every `tools/mk*` source fetch,
  `tools/fetch-wolf` and the census go through it (`tests/fetch-retry-selftest`). Build-input downloads go through its
  `--url` mode in the same way, checked against the pinned sha256 before it is kept: the release archives of
  `tools/fetch-wolf`, `fetch-lupin` and `fetch-limine`, the toolchain archives every `tools/mk*` stages, the packages
  of `tools/fetch-arch` and `tools/disktools`, and the census's downloads. `tools/fetch-busybox` alone keeps its own,
  shorter envelope, below: this helper's waits and floor would not fit the USB suite's 120-second fetch phase.
- `tools/fetch-busybox` also retries a failed download: three attempts at most, 25 seconds each (10 to connect),
  with exponential backoff of 1 and 2 seconds and a 90-second retry envelope, inside the USB test's unchanged
  120-second fetch phase ([#445](https://github.com/wolffe-lang/pax/issues/445)); `tests/mpx5-jobs` and
  `tests/mpx5-pelt` fetch BusyBox through it too. The archive and extracted binary still have to match their pinned SHA-256 digests;
  `tests/fetch-busybox-selftest` exercises real curl against a local HTTP server, including failures and recovery.
- When Ubuntu's archive cannot be fetched, the same `.deb` comes from Launchpad's librarian (`BUSYBOX_URL2` in
  `user/busybox.pin`, which keeps a build after the archive's pool drops it for a newer one): one attempt, bounded the
  same way, held to the same digests, and the fetch says so. In CI, BusyBox comes from the Actions cache under the
  `.deb`'s pinned sha256 when the cache holds it (`tests/ci-plan`'s P13). `mpx3-console` and `mpx5-jobs` fetch it in a
  step of their own before the suite, so a failed fetch stops the job there by name, and `tests/mpx5-jobs` stops its
  build at a failed fetch too. `mpx5-pelt` restores and saves it in unnamed steps around its suite, whose own fetch
  stops it by `fetch-busybox`'s line. `tests/mpx6-ext2` and `tests/mpx6-nvme`, which fetch it for a live Linux side
  alone and go on without it, only restore it.

## Hosts

| host | build an image | boot one (`qemu-run`, `tests/proof --image`) | gdb (`qemu-gdb`) |
|---|---|---|---|
| linux x86-64 (CI's ubuntu, the pool) | yes: binutils, cc, make, curl, xorriso | yes: `qemu-system-x86_64`; OVMF for UEFI; KVM used when `/dev/kvm` is usable | yes: gdb |
| macOS arm64 | **no**: no x86-64 ELF binutils or xorriso in the base system | **yes**, TCG: Homebrew's `qemu`, which ships its own UEFI firmware; CI's `macos-run` job boots the linux-built ISO on every trunk push and nightly, and on a pull request whose paths choose the proof | no gdb in the base system; `tools/qemu-run --gdb 1234` and lldb's `gdb-remote 1234` by hand |

- **CI**: `ubuntu-24.04` with QEMU 8.2.2, OVMF and xorriso from apt (TCG, and KVM for sixteen suites: see Continuous
  integration); the `macos-run` job boots the same ISO,
  checked by digest, with Homebrew's QEMU 11.1.1 (TCG). Linux jobs use Ubuntu 24.04, never `ubuntu-latest`, which moved
  to Ubuntu 26.04 (glibc 2.43, gcc 15, QEMU 10.2) under the workflow (#474). The planner and all pull requests use
  standard runners. On trunk pushes, schedules and trunk dispatches, `PAX_LARGE_RUNNER=pax-runner` opts the
  `mpx5-yew`, `mpx5-screen` and `mpx6-install` jobs into the larger runner. An unset or empty variable keeps them on
  standard; an unrecognized value warns and also uses standard. The larger runner group must be restricted to the
  trunk workflow. Both runner labels are checked against the Ubuntu 24.04 image. Set `PAX_LARGE_RUNNER=ubuntu-24.04`
  to switch new runs back to standard; GitHub does not move jobs that are already queued for the larger runner.
  Every hosted Linux suite that needs extra packages restores one exact Actions cache key derived from
  `tools/ci-packages.lock.json`. `tools/ci-packages` checks the size and SHA-256 of every file in the suite's
  set before running apt without indexes, sources, or network access. It skips packages the image already
  supplies at the locked version or newer. A missing or altered cached file, or an exact dependency the
  current image cannot satisfy without a downgrade, stops the job by name.
  A job whose own restore misses after that key was filled (a cache fault, or a repeat of single jobs after
  the entry has expired) logs a warning and fetches its own set, held to the same digests. The filling job reads
  its key back and fails without it, and then no suite starts, so all suites cannot miss at once unnoticed.
  One job fills a cold key from the dated Noble snapshot, or the live archive if it still serves exactly
  those bytes. It runs on a trunk push even when the planner has no suites to run: later pull requests can
  then see the trunk cache. The scheduled run checks all lock sets against its current image and reports
  the snapshot date; age alone does not change the lock. A weekly incompatibility is a nightly failure.
  To renew the lock deliberately, run `tools/renew-ci-packages --snapshot YYYYMMDDTHHMMSSZ --runner
  ubuntu24/IMAGE_VERSION` with the Ubuntu archive keyring and Python 3.11 or newer. Review the package
  and dependency diff, check all sets on the old and new runner images, and commit the lock. The tool
  uses the runner image's published inventory and verifies the snapshot's Ubuntu-signed indexes before
  putting any package version, size or digest in the lock.
- **NixOS**: nothing system-wide is needed. QEMU and xorriso come from a nix-shell and the UEFI firmware from nixpkgs'
  OVMF; use the **combined** `OVMF.fd` with no separate vars file, because the split `OVMF_CODE.fd` + `OVMF_VARS.fd`
  pair hangs in the firmware under KVM there:

  ```sh
  ovmf=$(nix-build --no-out-link '<nixpkgs>' -A OVMF.fd)/FV
  PAX_OVMF_CODE=$ovmf/OVMF.fd PAX_OVMF_VARS= \
    nix-shell -p qemu xorriso --run 'PAX_QEMU=$(command -v qemu-system-x86_64) tests/proof'
  ```
- **Arch-family Linux**: QEMU 11.1.1, xorriso and OVMF from the repositories build and boot everything (TCG or KVM).
- **macOS** (arm64): `tests/proof --image` on an ISO built elsewhere, as CI's `macos-run` does.

The QEMU binary is `$PAX_QEMU` (default `qemu-system-x86_64` on `PATH`) and the UEFI firmware `$PAX_OVMF_CODE` /
`$PAX_OVMF_VARS`, so every host supplies its own. The UEFI leg looks for OVMF at the distro paths in `tools/lib.sh`;
without it `tests/proof` skips that leg loudly, unless `PAX_REQUIRE_UEFI=1` (CI), when it fails.

## Layout

| Directory | Holds |
|---|---|
| `kernel/` | the wolf kernel, one module per subsystem (`kernel/README.md`), its `wolf.pkg` and the wolf and lupin pins |
| `boot/` | the Limine pin and configs, the kernel's entry and requests, port I/O, the control registers, the interrupt trampolines and the descriptor tables' storage (`start.S`, `io.S`, `cpu.S`, `isr.S`, `kernel.ld`), and the harness's assembly proof under `boot/stub/` |
| `user/` | what the images carry: the pins of every shipped program (`*.pin`), the typed sessions (`console/`), `su`, the probes (`elf/`, `net/`, and `muxwolf/`, px125's wolf-std probe with its own toolchain pin), `play/` and `tunes/`, `disktools/` (paxgpt, paxfat, paxext2, paxpart), `install/` (the guided installer), the fstabs and the shell's `$ENV` file |
| `tools/` | the harness: the fetchers by digest (`fetch-limine`, `fetch-wolf`, `fetch-lupin`, `fetch-usb-linux`) and the source fetches' one retry (`fetch-retry`), the builders (`build-kernel`, `mkimage`, `mkdisk`, `mkdistribution`, `mkinstall`, `mkgames`, `mkfsck`, `mk*` for each program), the QEMU drivers (`qemu-run`, `qemu-halt`, `qemu-fault`, `qemu-gdb`, `expect-serial`), the Linux sides (`linux-run`, `linux-net`, `linux-tree`, `linux-blk`, `linux-part`), the network tools (`net-peer`, `pcap-net`, `pcap-dhcp`, `dhcp-wire`, `gateway-probe`, `paxnet.py`, `paxtcp.py`), the metal stick for the network (`mkwire`), the font tools (`mkfont`, `screen-ref`), the USB tools (`check-usb`, `usb-write`, `usb-typing`), the installer tests' used disks (`used-disk`) and CI's planner (`ci-plan`, `ci-tiers.map`, `ci-retry`) |
| `font/` | the screen's font: Spleen 8×16 (BSD-2-Clause, with its licence), `extent.txt` (the code points drawn above U+00FF), `pax-extra.bdf` (PAX's own rows for the glyphs Spleen lacks) and `games-glyphs.txt` |
| `tests/` | the suites above, each with its fixtures in `NAME.d/`; `ci-budgets.d/` |
| `docs/` | `BOOT.md` (the boot protocol, the disks, the installer and rescue, argued), `SOURCES.md` (the consulted-sources log), `CENSUS.md` (every system call PAX serves, by name), `HISTORY.md` (how PAX got here, lane by lane) |
| `notes/` | one note per lane: its contract and evidence |

The plan lives in the wolf planning repository under `sprints/pax/`. How PAX came to be, in the order it was built, is
[docs/HISTORY.md](docs/HISTORY.md).
