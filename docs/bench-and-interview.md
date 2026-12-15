# STM32F411 bench and interview guide

## Build and provision a development board

1. Import the Bootloader and App_Blink projects into STM32CubeIDE. Select Release for both. The loader occupies the first 64 KiB. Check that the application linker script and vector table use 0x08010000.
2. From the repository root, run `python -m pip install cryptography pyserial`. With a native GCC compiler on PATH, run `python -B -m unittest discover -s tools`. These tests exercise the host sender, packet handling, receiver and signature checks.
3. Use the Ed25519 key matching the compiled public header. For a fresh development key, replace the 32 public bytes in `Bootloader/Core/Inc/bench_public_key.h` and rebuild the loader. Keep the private PEM on the signing machine.
4. On a blank 512 KiB target, program and verify the Release loader ELF and the Release application ELF with ST-Link. Check that the application binary generated from that same build is at most 16,304 bytes. The first signed package must match the active application exactly.
5. Hold KEY through reset to enter USB CDC mode. Release KEY and identify the port with `python -m serial.tools.list_ports -v`. The example uses COM8 and version 1 for first provisioning.

```powershell
python tools/sign_image.py App_Blink/Release/App_Blink.bin blink-v1.signed --key .bench-keys/development.pem --version 1
python tools/send_firmware.py COM8 blink-v1.signed --persist
```

Reset with KEY released to establish the initial backup. For a subsequent update, sign the new build with a fresh filename and a version higher than the confirmed backup. Stage it over USB CDC or USART2 and reset. After the verified v7 installation, the next trial requires version 8 or higher.

## Audit a saved capture

Read flash in hot-plug mode after the board boots. Save raw binary files with the exact lengths below. Inspect the first 16 bytes of each record to obtain its own package length, a little-endian 32-bit value at offset 4.

| File | Flash address | Bytes |
| --- | --- | --- |
| backup.bin | 0x08040000 | 16 + backup package length |
| candidate.bin | 0x08060000 | 16 + candidate package length |
| active.bin | 0x08010000 | Backup package length minus 80 |
| flags.bin | 0x08065000 | 8 |

Run the command for the expected outcome. Each directory holds one capture.

```powershell
python tools/verify_recovery.py captures/failed-trial rollback
python tools/verify_recovery.py captures/confirmed-trial promotion
```

For a different trust anchor, supply `--key-header` with the matching public header. The verifier checks both record CRCs, Ed25519 signatures, signed metadata, application vectors, active bytes, versions and markers. To establish when power was removed, keep the debugger log and the pre-cut flash capture alongside the post-boot evidence.

## Interview questions

**Why store two signed records when the CPU executes from one location?**

The application is linked for sector 4. Sector 6 holds a confirmed source for repairs. Sector 7 retains the new signed package while the loader replaces active flash. During promotion, sector 7 remains available until the sector 6 record is complete.

**What happens if a trial hangs before confirmation?**

The loader writes TRIED before installing the candidate. It verifies the copy and starts the independent watchdog before handoff. A hang leads to reset. With TRIED set and no healthy marker, the loader restores the signed backup. The blink demo checks the candidate payload and reaches a timed GPIO toggle before marking health. A real application needs health checks covering its critical functions.

**Why does the expected result change after confirmation?**

Before confirmation the fallback is v5. After v6 writes its health marker, the next boot can rebuild the backup from v6 even if promotion was interrupted. The loader writes the STG1 record marker last. A partial sector 6 record fails validation.

**How do CRC, signatures and version checks differ?**

CRC helps detect transfer errors. Ed25519 authenticates the header and payload against the compiled public key. The version comparison prevents an older candidate from replacing a valid newer backup. The version floor depends on writable flash and trusted debug access. Production deployment would need a protected trust anchor, key custody and a durable rollback policy.

**What does the bench evidence establish?**

The [hardware results](power-cut-evidence.md) document five power-cut checkpoints and two active-image faults. The [automated v10 test](relay-v10.md) recorded six cold starts and correctly stopped when the application did not blink. The erased-sector test started after erase completed. A cut during an erase or a flash programming pulse still needs a timed power switch and independent timing evidence. USB CDC and [USART2](usart2.md) share the signed staging path. The physical UART test on PA2/PA3 at 115200 8N1 verified v7 promotion.
