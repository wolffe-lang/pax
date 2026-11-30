# The owned console: kernel messages stay off a session's screen

pax#569 and pax#565. On an installed PAX booted `quiet`, a refused DHCP renewal drew three `dhcp:` lines
and an `ip:` line over a terminal multiplexer's two panes and a full-screen editor; without `quiet` a
child's exit line drew over the editor's document. Both are one fault: every kernel line went to the
screen whenever its level was below the console level, wherever the session's cursor was, in the
session's pen. This note states the rule that replaces that, what it costs and how it is held.

## The rule

**Once a session owns the console, nothing but that session draws on the screen, except a panic.**

- **Owned** means a session holds the console as its controlling terminal: the kernel's word for the
  console's session (`pax_tty_table`'s pair for terminal 1) is not 0. It becomes owned when the kernel
  starts the first process once the console is a terminal (that process leads a session and takes the
  console), when a session leader asks TIOCSCTTY, or when a session leader with no terminal opens the
  console. It stops being owned when the session's controlling process ends, or its leader asks
  TIOCNOTTY; a TIOCSCTTY that takes the console from another session hands it over at once. A
  multiplexer's panes are pseudo-terminals: a session that holds one owns nothing here, and the kernel
  writes no line of its own to any pseudo-terminal.
- **While owned**, every kernel line goes to COM1 (or, with no UART, the kernel's in-memory transcript)
  and to the kernel's record ring, and not to the screen, whatever its level and whatever `quiet` says.
  With no session holding the console (before the first program, between two sessions, after the last)
  the screen gets kernel lines exactly as before: by level against the console level.
- **A panic always draws.** The five paths that write a `PANIC` line (`panic.fail`, `panic`'s trap hook,
  the CPU-exception report, the stack-overflow report and the scheduler's double-run check) first mark
  the machine as dying. From then on every line reaches the screen, owned or not and whatever the console
  level: before this change a `loglevel=` of 4 or lower, or `dmesg -n 4`, hid a panic from the screen,
  because its lines carried no level and were stored at 4. On an owned screen the first such line first
  puts the screen in a known state (the parser back to its ground state, the default colours, the whole
  screen as the scrolling region, no pending wrap, the cursor shown) and starts at column 0 of a new row;
  nothing is cleared and the alternate screen is not left, so the program's last frame stays above the
  panic as evidence. COM1 receives the same bytes as before.
- **Also drawn, as before**: the session's own output and echo, the mouse pointer (an arrow over one
  cell; no cell of the grid changes), the boot's own lines before the first program, and the triage
  screen under the `triage` word (a panic of its own kind).

### On an installed system: where the boundary is

`/bin/init` (`user/init/init.lu`) and `/bin/login` make the sessions. The console is:

1. owned by pid 1's session from the kernel's start of pid 1 through the boot hooks (`init.lu:194`);
2. owned by no session from init's `ioctl(0, TIOCNOTTY, 0)` (`init.lu:195`) until the first login child's
   `ioctl(0, TIOCSCTTY, 1)` (`init.lu:468`, right after its `setsid()` at 467);
3. owned by that session through the login prompt and the whole login session (login execs the
   account's shell in the same process, so the shell leads the session);
4. owned by no session from the moment the shell ends. The kernel takes the console from the session
   in its own end of that process, before init's `wait(-1, 0)` (`init.lu:485`, in `wait_for`, called at
   201) returns; init's `session_end` (202), `hang_up` (203: SIGHUP and SIGCONT at 570-571, then up to
   2000 ms), any restart pause (205-211) and `console_back` (198) all run with the console unowned;
5. owned again at the next login child's TIOCSCTTY (`init.lu:468`).

So a line written at a login prompt before anyone has logged in is kept off the screen (the prompt is
owned), and a line written by a leftover of the ended session when init hangs it up is drawn.

## Where the kept lines are

- **`dmesg`**: every kernel line is a record in the kernel's ring. Root reads it (`sudo dmesg`; `-r`
  shows each record's level, `-w` waits for new ones, so `sudo dmesg -w` in a multiplexer pane shows
  them live). The ring is 128 KiB of records, each line up to 992 bytes; when it is full the oldest
  records go, whole, and a reader that falls behind sees the gap in the records' sequence numbers.
  Nothing in the ring survives a reboot.
- **`/var/log/kern.log`**: when `logd` runs (an installed system starts it from a boot hook), every record
  is appended there too, with its wall time, level and sequence number, and kept across reboots. It is
  rotated at 1 MiB into `kern.log.1` to `kern.log.4`, the oldest dropped, and any records the ring lost
  before `logd` read them are named by count and sequence in one `logd:` line.
- Lines that `quiet` stops the kernel from writing at all (a program's exec and exit lines, a renewal's
  DHCP exchange and the rest of the table in `kernel/README.md`) are in neither place; that is unchanged
  here.

## Why one choke point is enough

Every byte the kernel writes on the screen passes through one function. The screen is drawn by
`kernel/screen` alone; its `put` is called only by `serial.put` and `serial.put_tty`; `serial.put` is
called only by `kernel/log`'s three writers (a line's bytes, its end, and a program's write to
/dev/kmsg); `serial.put_tty` carries only the session's own output. So the rule is decided once, in
`kernel/log`, at a line's first byte, and every writer, the DHCP client and the process-exit narration
among them, is covered without being named. `tests/mpx5-kmsg`'s static step `CONSOLE-WRITERS` holds that
shape: it fails when a second caller of a drawing primitive appears, when a second module uses the
framebuffer's address to draw, when a path that writes a `PANIC` line does not mark the machine as dying
first, or when anything else does. It also prints every kernel line ending in the console kernel's
modules, with its level and whether `quiet` silences it, as the full list of writers.

## Prediction (written before the change)

1. `CONSOLE-WRITERS` is red at trunk, by name, for the five panic paths that do not mark the machine as
   dying; green after the kernel change, its primitive list the trunk's plus `kernel/log`'s one call to
   the screen's panic reset.
2. `CONSOLE-OWNED-NAK` (tests/mpx4-console-net, way `owned`: `quiet`, dnsmasq refusing the renewal, a
   full-screen probe on the console): red at trunk, the `NAK`, `unbound`, `bound` and `ip:` lines drawn
   over the probe; after the change the screen before the renewal and after the `ip:` line are
   byte-identical, the four lines are on COM1 in that order, and `dmesg -r` shows them at level 4.
3. `KLOG-FULLSCREEN-565` (tests/mpx5-yew), its classifier turned from a known failure into a requirement:
   red at trunk (the exact overlay), green after (the screen unchanged, the exit line on COM1 and in the
   ring).
4. `CONSOLE-OWNED-REFUSAL` (tests/mpx5-yew, `quiet`): a tty ioctl the console refuses by name, asked by a
   full-screen program; its line (level 4) is drawn at trunk, not after.
5. `CONSOLE-FATAL-DRAWS` (tests/mpx5-yew): a machine check injected through QEMU's monitor while the probe
   owns the screen; at trunk the `PANIC machine check vector 18` line starts at the probe's cursor, after
   the change at column 0 in the default colours with the `mce:` bank line, the probe's marker still on
   the screen.
6. `CONSOLE-FATAL-LOGLEVEL` (tests/mpx5-yew, `quiet loglevel=3`): the same panic; at trunk not on the
   screen at all, after the change on it.
7. `CONSOLE-UNOWNED-DRAWS` (tests/mpx5-yew): after the probe's session ends, `PAX: init … ended` and `halt`
   are on the screen, at trunk and after.
8. `CONSOLE-PROMPT-OWNED` (tests/mpx6-usb's quiet-refusal, a keyboard plugged in at the login prompt): the
   `xhci: keyboard …` line (level 4) is drawn over the prompt at trunk and kept off after; it is in
   `sudo dmesg -r` at `<4>`.
9. `CONSOLE-LOGOUT-UNOWNED` (the same suite, with `/bin/init`): a leftover of root's session writes a level-4
   record when init hangs the session up; it is on the screen at the next login prompt, at trunk and after.
10. The quiet-refusal rows that held an error-level USB refusal *visible* at the login prompt (R3, R4, R5)
    are turned by the rule: at the fixed head the prompt is unchanged and the refusal is in `dmesg` at
    `<3>`; their judge says so. R1 and R2 are unchanged.
11. No byte on COM1 changes in any suite, at either tier or firmware; no record in the ring changes.
12. At the kernel commit, before the harness commit, the suites that replay COM1 into a picture of the
    screen and compare it with QEMU's (tests/mpx3-screen's V5 and V6 and the other replaying checkers)
    are red: the exec and exit lines written inside a session are no longer on the screen. The harness
    commit adds `tools/screen-ref --owned`, which leaves those lines out of the replay only inside a run's
    session; its self-test shows that a kernel line drawn inside a session (the old fault) still fails the
    comparison.
13. `tests/mpx6-cpus`' `CPU-INVENTORY` is red at the kernel commit (its rows are keyed by line) until the
    inventory and protections files are regenerated, which adds no new kind of site.
14. Unchanged: mpx4-console-net C6, mpx5-kmsg's rows, mpx6-logs, mpx7-mux's cell verdicts, every row that
    reads only COM1.
15. One volatile word read per kernel line: nothing visible in mpx3-conspeed's numbers.

### A correction to the prediction, found while writing the rows

Prediction 5's red at trunk is not the `PANIC` line itself: a machine check's panic first writes its
`mce:` lines, and only the first of them starts at the probe's cursor (row 2, column 7, over the
marker, in the probe's red-on-blue pen); the `PANIC` line follows two rows down at column 0, still in
the probe's pen. The row therefore holds the marker's row unchanged, the `mce: bank 1` line above the
panic and the panic line's cells grey on black; each of the three is red at trunk.

### Three more, found by the first hosted run of every suite

- The prediction's list of existing rows that held the old drawing named mpx6-usb's R3, R4 and R5 and
  missed mpx5-burrowd's B43, which required a warning written to /dev/kmsg to be drawn on the console
  while root's session held it. Under the rule it is not drawn, and B43 failed by that name at the
  change's head ("at <4>: on the serial port, the screen NOT drawn") on all four legs. B43 is turned
  like R3-R5: neither level draws, the warning is on the serial port and in the ring at level 4.
- `CONSOLE-OWNED-REFUSAL` failed at the change's head for its judge, not the kernel: the probe writes
  its `KLOG-REFUSED r=-1 errno=25` report right after the screen's restore, on that line, and the tty
  doubles its carriage return, so a pattern anchored at a line's start never matched. The screen and
  ring parts passed. The judge's self-test now holds COM1 as the probe writes it (red first).
- The harness series moved every replay that compares a screendump with COM1 to the owned view but
  tests/mpx5-yew's own Y2 (the probe's halted screen), written inline in the suite rather than in a
  checker. At the change's head Y2 failed on all four legs; its picture is exactly the owned replay of
  the boot and not the plain one (and the reverse at a head without the kernel change). Y2 now replays
  with `--owned` like the rest.

## Rows and plants

| Row | Where | Red first at | Its plant (one commit, one file, one hunk, off the fix) |
|---|---|---|---|
| CONSOLE-WRITERS | tests/mpx5-kmsg (static) | the gate's own commit, by name, for the five panic paths | a second caller of `serial.put` in kernel/log |
| CONSOLE-OWNED-NAK | tests/mpx4-console-net, way `owned` | the row's commit (the kernel unchanged) | the DHCP refusal marks the machine as dying (its lines drawn) |
| KLOG-FULLSCREEN-565 | tests/mpx5-yew | the row's commit: the exact old overlay is now a FAIL by name | kernel/log lets info lines past the owner |
| CONSOLE-OWNED-REFUSAL | tests/mpx5-yew | the row's commit | kernel/log lets level-4 lines past the owner |
| CONSOLE-FATAL-DRAWS | tests/mpx5-yew | the row's commit (the marker overwritten, the panic in the probe's pen) | the CPU-exception report does not mark the machine as dying |
| CONSOLE-FATAL-LOGLEVEL | tests/mpx5-yew | the row's commit (the panic hidden by `loglevel=3`) | a dying machine's lines held to the console level again |
| CONSOLE-UNOWNED-DRAWS | tests/mpx5-yew | a guard: green before and after | a console no session holds treated as owned after the first program |
| CONSOLE-PROMPT-OWNED | tests/mpx6-usb (quiet-refusal) | the row's commit | the keyboard attach line marks the machine as dying |
| CONSOLE-LOGOUT-UNOWNED | tests/mpx6-usb (quiet-refusal) | a guard: green before and after | a program's /dev/kmsg record never drawn |
| R3, R4, R5 (turned) | tests/mpx6-usb (quiet-refusal) | the row's commit (the refusal drawn over the prompt) | kernel/log lets error lines (level 3) past the owner |
| B43 (turned) | tests/mpx5-burrowd | a head without the kernel change (the warning drawn over root's prompt) | the level-4 plant above (`refusal`) |
| owned-replay O1-O7 | tests/mpx3-screen (static self-test of tools/screen-ref) | its own commit, before `--owned` existed | O6 is the plant in kind: the old overlay must still fail |

The harness change (tools/screen-ref's `--owned` and the replays that use it) is its own series:
the self-test first (red: no owned view), then the view, then the checkers. Its evidence that it does
not hide the fault: O6 and O7 (a kernel line drawn inside a session still fails the owned replay),
and the replaying suites red at the kernel commit before the harness commit (exec and exit lines no
longer on the screen) and green after.

## Decisions

- The rule's console is the screen. COM1 and the ring keep every line written: COM1 is the kernel's
  log wire and every suite's evidence that a writer fired; a machine without a UART (an installed
  desktop) loses nothing, the ring and kern.log having the lines.
- Owned means a session holds the console as its controlling terminal, the login prompt and pid 1's
  boot hooks included; a multiplexer's panes are pseudo-terminals and own nothing.
- A panic is marked once, by the paths that write a `PANIC` line, rather than by a level on each line;
  the mark is sticky, so the machine-check banks and the stop's lines draw too, and it beats the console
  level, which used to hide a panic under `loglevel=4` or lower.
- The census compares the drawing primitives' callers, the framebuffer's users and the panic paths; it
  prints the list of writers but does not compare it, because every writer passes the one choke point.
- Lines that `quiet` stops the kernel writing stay unwritten here; writing them at info is a separate
  change (it changes COM1 under `quiet`).
- The replays leave out a session's kernel lines by their shapes, inside each run's session only; a
  marker on COM1 would have changed every transcript, and a debug word restoring the old console would
  test what nobody ships. No command-line word opts out of the rule, and nothing is replayed or
  summarised at a logout.
- The panic row's machine check goes through the row's own third QEMU monitor, so tools/ps2-session is
  unchanged.

## Evidence index

Local (python3 only, no kernel built):
- CONSOLE-WRITERS: red at trunk's tree and at its own commit (eleven FAIL lines, the five panic paths by
  name, and `screen.panic_reset` not yet called), green at the kernel commits; red by name at the
  plants that add a second `serial.put` caller, a `log.fatal()` outside the panic paths (two plants), or
  drop one from a panic path.
- Self-tests green at the final head: console-census (14 cases), owned.py (12), ownership (13),
  mpx4-console-net's owned.py (6), quiet-refusal's judge, owned-replay O1-O7 (red before
  `--owned`, 14 lines green after), every other mpx5-yew self-test, tests/ci-plan (514 lines),
  tests/mpx6-cpus' census (red at the kernel commit, 540 sites after the regeneration).

On test machines with KVM and in CI, not by this change's author: the red take at the rows' head, the
kernel take before the harness, the green take at the final head, one take per plant; every suite at
tier all on the pull request. Their records are cited in the pull request as they come.

## Not done here

- No boot was run by this change's author; every row's red and green above that needs QEMU is a
  prediction until its take.
- The Linux comparison is from documentation, not measured.
- A serial terminal used as the session's display still gets kernel lines with the session's output:
  COM1 is outside the rule.
