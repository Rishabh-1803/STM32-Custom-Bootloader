# Final project scope

One of the four agreed items is complete. Close the project when each has evidence against its acceptance criteria. Keep unverified properties explicit. A successful build, simulation or development release does not close a hardware or production requirement.

| Work item | Existing evidence | Remaining evidence |
| --- | --- | --- |
| [Encrypted firmware packages](https://github.com/Rishabh-1803/STM32-Custom-Bootloader/issues/11) | [Optional encrypted transport](encrypted-updates.md) passed host tests, five device rejections with unchanged flash, USB v8 promotion, v9 rollback and v10 promotion. | Complete for the private USB bench profile. |
| [Automated hardware-in-the-loop testing](https://github.com/Rishabh-1803/STM32-Custom-Bootloader/issues/6) | Manual fault tests, readbacks and a [RAM controller](../bench/relay_ram/README.md) with one unloaded 12-second sequence. Trace and readback checks passed on simulated inputs. | Physical automated cycles with independent power and boot observations, failure detection and reproducible logs. Qualify only measured timings. |
| [Production key management](https://github.com/Rishabh-1803/STM32-Custom-Bootloader/issues/12) | Protected development PEM copies and an [offline release rehearsal](release-station.md) with separate approval, signing and policy keys, serialized acceptance and restore tests. | Production custody, signing authorization, separation from development, audit, rotation, revocation and recovery demonstrations. |
| [Protected anti-rollback storage](https://github.com/Rishabh-1803/STM32-Custom-Bootloader/issues/13) | The installed loader compares writable records. An [opt-in host model](version-floor.md) tests replay, interrupted commits and exhausted storage across 49 simulated reset checkpoints. | A protected persistent floor that survives loss or replay of ordinary records, with interrupted promotion and recovery tests. |

The ESP32-S3 is optional bench equipment for relay control. The Blackpill firmware and desktop application have no runtime dependency on it. Leave it disconnected unless needed for the fixture. No additional features or release guarantees are implied.

## Distribution

A Git tag selects source. The matching GitHub prerelease holds downloadable development builds. Each release uses the tagged loader source and an archived signed application. The fixture versions are independent of Git tags.

| Release | Signed blink baseline |
| --- | --- |
| [v0.2.0](https://github.com/Rishabh-1803/STM32-Custom-Bootloader/releases/tag/v0.2.0) | v2 |
| [v0.3.0-rc.1](https://github.com/Rishabh-1803/STM32-Custom-Bootloader/releases/tag/v0.3.0-rc.1) | v7 |

For a **blank STM32F411CEU6 Blackpill with 512 KiB flash**, download `Blackpill-blank-board.hex`, `FLASHING.txt` and `SHA256SUMS.txt` from the same release. Check hashes before programming. Use STM32CubeProgrammer with ST-Link and verification enabled. The HEX carries loader, active application and confirmed backup at their own addresses. Sector 7 must be erased. Do not use the factory image for an in-place upgrade or on a board holding data.

| File | Role |
| --- | --- |
| Bootloader.bin | Loader at 0x08000000 |
| App_Blink.bin | Archived application at 0x08010000 |
| BackupRecord.bin | Required signed baseline record at 0x08040000 |
| App_Blink.signed | Transport package only. Never program it directly as a BIN. |

The combined images are assembled and checked offline. A physical cold boot of each exact published build is still unverified. These releases use the public development trust anchor. The public test fixtures in `fixtures/` contain only the signed demo packages, encoded as Base64. No private key is needed to reproduce the image assembly.
