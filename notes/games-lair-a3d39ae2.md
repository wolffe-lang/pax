# The games at lair a3d39ae2 (written before the first change)

Base: trunk `3c222968`. The installer's three games move to their trunks' current commits, which all name one engine:

| game | was (engine) | now (engine) |
|---|---|---|
| pack | `27848095` (lair `aa6c4dc0`) | `d6fd1ffb` (lair `a3d39ae2`) |
| cub | `6a1db765` (lair `74b89744`) | `16c42302` (lair `a3d39ae2`) |
| trail | `24099a81` (lair `57870143`) | `b51d854d` (lair `a3d39ae2`) |

Each codeload archive was read twice with the same digest; each game's `lair.pin` names `a3d39ae2`. The engine moves
89, 57 and 77 commits from the three old engines, and its toolchain from wolf 0.2.35 and lupin 0.1.56 to wolf 0.2.42
and lupin 0.1.63, so every game binary changes. cub moves 434 commits, pack 40 (one source file: its version), trail 26.

## Why now
`tools/mkgames` runs each game's engine's own `fetch-toolchain`. At the old engines it downloads with `curl --retry 3`,
which does not try again after an HTTP status curl does not count as transient, such as the 618 GitHub answered a
release download with. At `a3d39ae2` it downloads through `fetch_url` (`tools/lib-fetch.sh`): `--retry-all-errors`,
`--connect-timeout 30`, `--max-time 600`, a named `FETCH-FAILURE` line. pax cannot patch the engine (the games are
built unmodified), so the pin is the lever, and a row holds it.

## What PAX can see change
- **Terminal bytes.** None at start or exit: the engine's enter and leave bytes and its renderer are the same at all
  four engines. No game asks for a mouse, paste, focus or synchronized-output mode.
- **Keyboard.** cub asks for the kitty keyboard protocol (`CSI ? u`) and waits at most 150 ms; it pushes flags only
  on an answer. It already did at its previous pin. PAX's console does not answer (notes/px125-multiplexer-readiness.md,
  B4), and the games suite's logs at the previous pins show the query three times and no push. pack and trail stay
  on the engine's legacy input path and ask nothing; the keys PAX's console sends (arrows, `ESC [ 1 ; 2 A`-`D`, Space,
  Enter, `q`) map as before.
- **Sound.** cub writes its score as WAVs under `~/.cub/sound/` at each start that is not a replay: 25 parts, about
  88 MB (11 parts and about 37 MB before), before it opens its screen. It then looks for `paplay`, which PAX lacks, and
  runs silent. The engine never opens `/dev/dsp`. pack and trail have no sound.
- **Disk.** cub keeps a saves list (`~/.cub/registry`, written through a temporary file, fsync, rename and a directory
  fsync, under a lock file made with O_EXCL), its save (CUB 9, journey 8; it reads CUB 4 to 9), and a recording of
  each live run under `~/.cub/replays/` when no `--record` is given.
- **Glyphs.** The union of the three lists grows from 262 to 273 code points: eleven braille patterns for cub, and
  U+259B is trail's too. All are in the font already.

## The rows
- `tools/mkgames` (new): after the engine is staged and held to its archive, and before any toolchain download, the
  command the engine's `fetch_url` would run is read from `fetch_url_argv`; without `--retry-all-errors` and a
  `--max-time`, the build stops: `mkgames: NAME: the engine REV's toolchain fetch does not retry through any error`.
  Red at every engine the old rows pin; at `a3d39ae2`, `the engine's toolchain fetch retries through any error,
  bounded (600 s)`.
- `tests/mpx6-games` G0 (existing): with the rows moved and the glyph list not, `font/games-glyphs.txt is NOT the
  union of the pinned archives' docs/GLYPHS.md (273 code points: pack 18, cub 270, trail 18)`; green with the list.
- `tests/mpx6-games` G4 (new lines): each typed run's keyboard, read from its bytes by `compare.py keyboard`: cub's
  query written, no push and no pop after it, no exact keyboard mode in its record; no query from pack or trail.
- `tests/mpx6-games` G7 (new): `Games/cub/cub --tier rich` typed at the console, its title (`any key begins`) reached
  after it reads its saves list and writes its WAVs, left by `q`; the main screen back with the cursor shown, and its
  query unanswered. Before this, cub ran on the console only as a replay or with `--no-title`.
- Every other row of the suite (G0-G6) stands as it was, on both firmwares and both kernel tiers.

## Limits
- The suite boots under TCG in a 1 GiB guest; the owner's display size, a USB keyboard and a real disk are not
  measured here.
- The games' own `tools/fetch-lair` fetches the engine with git and no retry (pack#58, cub#103, trail#20). It stays
  in this build's path until the games change it and the rows move again.
- cub's import of an older save restored onto a new install is not typed on PAX.
