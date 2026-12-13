# Public package install in a console guest

`pxg-molt.py` tests the production `/bin/pxg` and CA bundle in a PAX release console. It uses the console kernel and a digest-checked console cpio. The test boot changes the run list and mount table, and adds test files; it does not replace pxg, networking or the CA bundle. The package root is under the ordinary `pax` user's home on a disposable ordered ext3 drive. The guest builds new trust state, refreshes metadata, installs `molt=0.1.0-1`, checks the length and SHA-256 of the cached signed objects and the installed binary, runs that binary, then removes it. The serial log distinguishes failure before boot, trust refresh, installation and execution.

On an x86-64 Linux test host, stage the normal `mkdisk`, `mkimage` and `qemu-halt` inputs first: the pinned e2fs image in the local container engine, the pinned Limine cache, QEMU and xorriso. Supply the release cpio's SHA-256 from its independently checked image record and the matching console kernel ELF. `--work` must name a new directory. From the PAX checkout, set `CONSOLE_CPIO`, `CONSOLE_SHA256`, `CONSOLE_ELF`, `WORK` and `FIXTURE` to the staged input and output paths, then run:

```sh
python3 -I tests/mpx6-install.d/pxg-molt.py \
    --console-cpio "$CONSOLE_CPIO" --console-sha256 "$CONSOLE_SHA256" \
    --kernel "$CONSOLE_ELF" --work "$WORK/offline" --fixture "$FIXTURE"
```

Use this form on CI. The guest has no network device and reads a local repository at the recorded verification time. Stage the capture with the image inputs before the offline row; the row never fetches a fixture. Its SHA-256 is `15225f5a429d85cf56a28aec8be3a1ae9c974aa40d008e11260a2aa7400d704f`. It records the public repository as of `2026-12-13T09:16:24Z`: root 1, timestamp 23, snapshot 7 and targets 5, with each signed manifest/buildinfo pair and just molt's payload. The same client verifies the signatures in the replay; the host's artifact check does not replace signature verification. The package's source is [molt v0.1.0](https://github.com/wolffe-lang/molt/tree/1069830417068028d7059ef7a0a522aa80bf0c5a), also identified by the signed build information in the capture. The anchor is [paxage's published fingerprint](https://github.com/wolffe-lang/paxage/blob/trunk/docs/TRUST-ANCHOR.md).

For a deliberate live test, replace `--fixture "$FIXTURE"` with `--live` and use a new work directory. The guest uses QEMU user networking, the image's DHCP and TLS settings, and the actual time. No host proxy or staged package content is used. An unavailable service or expired metadata fails this run; it does not silently fall back to the capture.
