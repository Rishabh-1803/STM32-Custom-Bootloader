# Single-board project closeout

The revised scope is complete as of 15 December 2026. The existing STM32F411 Blackpill can stay on v10. The ESP32-S3 and relay were used for earlier tests only. No new hardware, wiring or repeated manual test sequence is required.

| Feature | Evidence | Limit |
| --- | --- | --- |
| [Encrypted updates](encrypted-updates.md) | Five rejections with unchanged flash, v8 installation, v9 rollback and v10 promotion | Private USB development profile |
| [Automated cold starts](relay-v10.md) | Six observed recoveries, one missing heartbeat detected, matching readbacks | No timing claim during active flash operations |
| [Offline signing](offline-station.md) | Encrypted role keys, approval, transactional signing, rotation, retired-key rejection and audit recovery. The disconnected container rehearsal and host C tests passed. | Production custody and physical signer replacement removed from scope in [#12](https://github.com/Rishabh-1803/STM32-Custom-Bootloader/issues/12) |
| [Version checks](version-floor.md) | Installed loader compares writable records. The separate journal simulation passed 49 restart checkpoints. | Protected device storage and permanent provisioning removed from scope in [#13](https://github.com/Rishabh-1803/STM32-Custom-Bootloader/issues/13) |

## Routine checks

With the [host dependencies](bench-checkpoint.md) installed, run `python -B -m unittest discover -s tools`. The tests replay recorded signals and simulate faults without opening a board connection. GitHub Actions builds the firmware and desktop updater. The earlier bench instructions are retained for reference only.

The final local suite passed 80 tests. Run `python -B tools/offline_station.py demo` for the standalone signing demonstration. It uses synthetic data, creates temporary credentials and leaves v10 unchanged. The [network-disabled rehearsal](https://github.com/Rishabh-1803/STM32-Custom-Bootloader/actions/runs/49502642000) used disposable credentials in a Linux container. Production key custody and device trust updates are outside the project.

## Optional recovery with STM32CubeProgrammer

A private full main-flash HEX from a known good board is a recovery copy. It contains confidential material. Keep it out of Git and cloud uploads. Only restore to the same board when the loss of all current main-flash contents is acceptable. Confirm the file digest and the 512 KiB device first. Use ST-Link as the sole target power path, open the HEX in STM32CubeProgrammer and enable verification. The HEX supplies its own addresses from 0x08000000 through 0x0807FFFF. Leave option bytes, OTP and debug protections unchanged. No restore is needed for a healthy board.

## Distribution

A Git tag selects source. The matching GitHub release holds downloadable development builds. Each release uses the tagged loader source and an archived signed application. The fixture versions are independent of Git tags.

| Release | Signed blink baseline |
| --- | --- |
| [v0.3.0](https://github.com/Rishabh-1803/STM32-Custom-Bootloader/releases/tag/v0.3.0) | v7, final public demo with Windows updater |
| [v0.2.0](https://github.com/Rishabh-1803/STM32-Custom-Bootloader/releases/tag/v0.2.0) | v2 |
| [v0.3.0-rc.1](https://github.com/Rishabh-1803/STM32-Custom-Bootloader/releases/tag/v0.3.0-rc.1) | v7 |

For a **blank STM32F411CEU6 Blackpill with 512 KiB flash**, download `Blackpill-blank-board.hex`, `FLASHING.txt` and `SHA256SUMS.txt` from the same release. Check hashes before programming. Use STM32CubeProgrammer with ST-Link and verification enabled. The HEX carries loader, active application and confirmed backup at their own addresses. Sector 7 must be erased. Do not use the factory image for an in-place upgrade or on a board holding data.

| File | Role |
| --- | --- |
| Bootloader.bin | Loader at 0x08000000 |
| App_Blink.bin | Archived application at 0x08010000 |
| BackupRecord.bin | Required signed baseline record at 0x08040000 |
| App_Blink.signed | Transport package only. Never program it directly as a BIN. |

The combined images are assembled and checked offline. A physical cold boot of each exact published build is still unverified. These releases use the public development trust anchor. The public build fixtures are Base64-encoded signed demo packages. The `fixtures/relay-v10` directory contains only observations and a report. No private key is needed to reproduce the image assembly.
