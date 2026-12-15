# Final project scope

Two of the four agreed items are complete for this bench. Close the project when each has evidence against its acceptance criteria. Keep unverified properties explicit. A successful build, simulation or development release does not close a hardware or production requirement.

| Work item | Existing evidence | Remaining evidence |
| --- | --- | --- |
| [Encrypted firmware packages](https://github.com/Rishabh-1803/STM32-Custom-Bootloader/issues/11) | [Optional encrypted transport](encrypted-updates.md) passed host tests, five device rejections with unchanged flash, USB v8 promotion, v9 rollback and v10 promotion. | Complete for the private USB bench profile. |
| [Automated hardware-in-the-loop testing](https://github.com/Rishabh-1803/STM32-Custom-Bootloader/issues/6) | [Six observed v10 cold starts](relay-v10.md), a KEY-held abort before the second cut, matching signed SWD readbacks and offline trace replay. | Complete for monitored cold starts. No timing claim for power loss during flash operations. |
| [Production key management](https://github.com/Rishabh-1803/STM32-Custom-Bootloader/issues/12) | Protected development PEM copies and an [offline release rehearsal](release-station.md) with separate approval, signing and policy keys, pre-signing version reservations, exact acceptance, isolated public-key builds and retired-key rejection in the host boot path. | Production custody, signing authorization, separation from development, audit, rotation, revocation and recovery demonstrations. |
| [Protected anti-rollback storage](https://github.com/Rishabh-1803/STM32-Custom-Bootloader/issues/13) | The installed loader compares writable records. The [opt-in C journal](version-floor.md) passed 49 simulated reset checkpoints and rejected 256 record bit faults and 254 partial lock values. It has no physical driver. | A protected persistent floor that survives loss or replay of ordinary records, with interrupted promotion and recovery tests. |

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

The combined images are assembled and checked offline. A physical cold boot of each exact published build is still unverified. These releases use the public development trust anchor. The public build fixtures are Base64-encoded signed demo packages. The `fixtures/relay-v10` directory contains only observations and a report. No private key is needed to reproduce the image assembly.
