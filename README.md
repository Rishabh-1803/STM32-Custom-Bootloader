# STM32F411 Blackpill bootloader

## Final scope

The [single-board scope](docs/final-scope.md) is complete. Encrypted USB updates reached v10 on the Blackpill. The [relay test](docs/relay-v10.md) recorded six successful cold starts and detected a missing heartbeat. The signing and version-floor experiments run offline. No further wiring, relay tests, key replacement or permanent provisioning is required.

Run `python -B -m unittest discover -s tools` for software verification. The [v0.3.0 final project release](https://github.com/Rishabh-1803/STM32-Custom-Bootloader/releases/tag/v0.3.0) includes the Windows updater and a [blank-board development image](docs/final-scope.md#distribution) with signed v7. The encrypted v10 profile stays private. Keep a working v10 installation in place.

## Try the signing station

With Python 3.10+ and cryptography 44+ installed, run the disposable rehearsal from the repository root.

```powershell
python -B tools/offline_station.py demo
```

The [offline signing station](docs/offline-station.md) verifies role approvals, signs a reserved request, rejects a retired signer and checks a restored audit history. The Windows demo uses temporary keys and synthetic data. The [isolated Linux run](https://github.com/Rishabh-1803/STM32-Custom-Bootloader/actions/runs/49502642000) ran with networking disabled. No device, VM setup or permanent key is needed for the demo. Your installed version stays at v10.

## Boot and update modes

Hold PA0 KEY through reset for USB CDC or USART2 update mode. With KEY released the loader checks the signed recovery and candidate records, compares the selected payload against active flash, and repairs it if necessary before handoff. USART2 supports diagnostic echo and signed YMODEM updates at 115200 8N1. The loader arms the independent watchdog before the first trial handoff. A hung trial resets automatically and restores the confirmed image. App_Blink confirms after its GPIO and timing check, then resets for promotion.

| Region | Start | Capacity |
|---|---|---|
| Loader | 0x08000000 | 64 KiB |
| Active app (sector 4) | 0x08010000 | 64 KiB |
| Reserved (sector 5) | 0x08020000 | 128 KiB |
| Confirmed signed package (sector 6) | 0x08040000 | 128 KiB |
| Staging sector 7 | 0x08060000 | 128 KiB |

The current receiver buffers up to 16 KiB in SRAM. A signed package supports 16,304 payload bytes. Its little-endian header contains four ASCII bytes F411, the 32-bit application address, a positive 32-bit version and a 32-bit payload length. The 64-byte Ed25519 signature covers the 16-byte header and the entire payload. Sector 7 stores the signed package inside the existing STG1 readback record. Firmware verifies the package before unlocking flash. A rejected save preserves the previous candidate.

See the [USART2 procedure and signed v7 results](docs/usart2.md), [bench and interview guide](docs/bench-and-interview.md) and [power-cut evidence](docs/power-cut-evidence.md).

## Hardware setup

![STM32F411 Blackpill in the center, blue ST-Link V2 at lower left and ESP32-S3 board at upper right](docs/blackpill-uart-bench.webp)

*Bench wiring with USB cables disconnected.* The blue ST-Link V2 powers the Blackpill and provides SWD for programming and flash readback. The ESP32-S3 board provides a CH343 USB-to-UART bridge through its COM socket.

| ESP32-S3 header | Connection for this bench |
| --- | --- |
| RST | GND on the ESP32-S3 board to hold its processor in reset |
| GND | Blackpill GND |
| RX | Blackpill PA3 (USART2 RX) |
| TX | Blackpill PA2 (USART2 TX) |

The header labels describe the ESP32 processor. The CH343 transmits on the line labeled RX and receives on TX. The two boards share ground and use separate power supplies. For the UART test, connect the ST-Link and the COM socket to the PC. Hold Blackpill KEY through reset, release KEY and use the CH343 port at 115200 8N1.

## Test automation and key storage

See the [student project checkpoint](docs/bench-checkpoint.md) for repeatable RAM transfers, JSONL reports, read-only promotion checks, the optional ESP32-S3 relay fixture and encrypted development key copies. Timing inside individual flash operations is outside this scope.

## Encrypted USB transport

The [private F4E1 bench profile](docs/encrypted-updates.md) wraps a signed update in authenticated encryption and limits the application to 16,196 bytes. The normal build and existing release binaries keep their original format. USB installation and five rejection cases passed on an STM32F411. An unconfirmed v9 trial rolled back to v8 and a subsequent v10 update passed. Do not share the private loader because it embeds the transport key.

## Desktop updater

Run `python tools/desktop_updater.py` or download the [Windows x64 build](https://github.com/Rishabh-1803/STM32-Custom-Bootloader/actions/workflows/desktop.yml). The [desktop walkthrough](docs/desktop-updater.md) covers offline signature checks, USB and UART RAM tests, flash staging, session logs and read-only ST-Link verification. A successful save is only the staging step. Verify promotion against the exact signed package with `python tools/check_promotion.py <signed-file>`.

## Automated builds and offline verification

[Host tests](https://github.com/Rishabh-1803/STM32-Custom-Bootloader/actions/workflows/host-tests.yml) run the Python tools and production C logic with simulated flash. [Firmware builds](https://github.com/Rishabh-1803/STM32-Custom-Bootloader/actions/workflows/firmware.yml) compile the loader and blink application for Cortex-M4. Download unsigned ELF, BIN, map files and `sizes.json` from a successful run within 14 days. The build never needs a private key.

With Arm GNU Toolchain and newlib-nano on PATH, run from the repository root:

    python tools/build_firmware.py

Alternatively pass `--toolchain-bin` with the directory containing arm-none-eabi-gcc. Outputs go to `.build/firmware/`. Check for a successful exit before using any output. RAM figures include linked data and BSS reservations. They do not measure peak stack use. The application has a 64 KiB slot but must fit the smaller 16,304-byte payload limit to use this updater.

For example, if the confirmed board version is 7 and the local development key matches the board, prepare and check a new package offline:

    python tools/sign_image.py .build/firmware/App_Blink.bin .build/firmware/blink-v8.signed --key .bench-keys/development.pem --version 8
    python tools/verify_package.py .build/firmware/blink-v8.signed --current-version 7 --reference .build/firmware/App_Blink.bin

Use the actual confirmed version from readback. The verifier checks the signature, target, vectors, version and exact payload. It prints SHA-256 hashes and never opens a port. For another trust anchor supply `--key-header`. A successful check does not establish board compatibility or application health.

## Bench build and test

Build Bootloader in CubeIDE using Release. The unoptimized Debug configuration exceeds the 64 KiB partition. Build App_Blink separately. Program Bootloader/Release/Bootloader.elf over SWD with readback verification, preserving the app sector.

Install Python packages cryptography and pyserial. For host tests install GCC on PATH and run these commands from the repository root.

    python -B -m unittest discover -s tools
    python tools/sign_image.py App_Blink/Debug/App_Blink.bin Bootloader/Debug/blink-v1.signed --key .bench-keys/development.pem --version 1
    python tools/send_firmware.py COM8 Bootloader/Debug/blink-v1.signed --persist

Use the enumerated CDC port. The signer requires a fresh output filename. Only the public bench key is compiled into the loader. The matching private PEM is unencrypted and kept in the ignored .bench-keys directory on the development PC. Treat it as a disposable development credential. For another board, provision your own signing key, replace the public key and rebuild. Production key custody and provisioning require a separate release process.

The C verifier uses Monocypher 4.0.2 from LoupVaillant/Monocypher, including its optional Ed25519 implementation. Upstream license notices are retained in the four source and header files.


## Trial boot and recovery

First provisioning requires a signed candidate whose payload already matches the active app. The loader copies it to sector 6 and verifies it there. For a higher signed version, it marks the trial in sector 7 before updating sector 4. The application checks that it is the candidate and records its health after its first successful blink delay. On the following reset the loader promotes a confirmed trial or restores the previous signed package. The version floor comes from the valid backup and assumes trusted SWD access.

## Development timeline

| Date | Recorded milestone |
|---|---|
| August 18-25, 2026 | Relocated blink application, button-selected loader handoff and interrupt fix in Git history. |
| November 18, 2026 | Handoff documented the flash-budget review, dual-transport plan and pending bench tests. |
| December 10, 2026 | Native USB and standalone blink bring-up. The local milestone bundle includes commits a4e1b71 and de199e6. |
| December 11, 2026 | Verified RAM reception, signed flash staging and independent readback. Published the implementation in PR #9. |
| December 12, 2026 | Verified signed v7 staging over USART2, automatic confirmation and backup promotion by SWD readback. |
| December 15, 2026 | Verified [six cold starts and a missing heartbeat](docs/relay-v10.md) on private v10. Published [v0.3.0](https://github.com/Rishabh-1803/STM32-Custom-Bootloader/releases/tag/v0.3.0) with the public v7 demo and Windows updater. |
