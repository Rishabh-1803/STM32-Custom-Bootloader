# Student project checkpoint

## Final scope

The [single-board scope](final-scope.md) is complete. Encrypted USB updates reached v10 on the Blackpill. The [relay test](relay-v10.md) recorded six successful cold starts and detected a missing heartbeat. The signing and version-floor experiments run offline. No further wiring, relay tests, key replacement or permanent provisioning is required.

Run `python -B -m unittest discover -s tools` for software verification. The [v0.3.0 release](https://github.com/Rishabh-1803/STM32-Custom-Bootloader/releases/tag/v0.3.0) includes the Windows updater and a [blank-board image](final-scope.md#distribution) with signed v7. Keep a working v10 installation in place.

The signed package limit is 16 KiB. Use the reference that matches the installed loader and application. The v7 examples below apply to the original signed profile. The v10 bench uses a private encrypted loader. Checkout does not provision the board.

| Evidence | Coverage |
| --- | --- |
| Software | Run `python -B -m unittest discover -s tools` with Python 3.10+, cryptography 44+, pyserial and host GCC. The boot tests cover 40 simulated restart points in the default profile and 49 in the [version-floor experiment](version-floor.md). |
| Original board | [Physical power cuts and recovery](power-cut-evidence.md), [UART installation](usart2.md) |
| Desktop | [Offline verification, RAM test, staging and promotion](desktop-updater.md). Retain physical transfer logs separately. |
| Bench automation | The [RAM fixture](../bench/relay_ram/README.md) monitors power and PC13. The simpler Arduino sketch below only acknowledges commands. |

## Repeatable bench session

Run each phase separately from the repository root. Each invocation creates a unique directory under `.build/bench/` with UTC events in `events.jsonl`. Inspect the final event. A missing finish or an aborted run needs investigation. These directories are ignored by Git. Archive selected results separately after checking paths for private information.

**Offline replay.** Substitute your own directory containing active.bin, backup.bin, candidate.bin and flags.bin. This command never connects to hardware.

```powershell
python tools/bench_run.py promotion Bootloader/Debug/uart-v7.signed --capture PATH_TO_CAPTURE
```

**RAM checks.** Use the actual port and the signed package for the installed loader. Hold KEY through RESET, release KEY, then run one command with the desktop updater closed. Re-enter update mode before changing transport. These commands send no flash-save request.

```powershell
python tools/bench_run.py ram COM8 Bootloader/Debug/uart-v7.signed --count 3
python tools/bench_run.py ram COM7 Bootloader/Debug/uart-v7.signed --uart --count 3
```

**Monitored cold starts.** Follow the [v10 procedure and evidence](relay-v10.md) to reproduce the offline check. For a physical run use the [ESP32-S3 RAM controller](../bench/relay_ram/README.md). It must be reloaded after an ESP32 reset. Remove the UART bridge strap and Blackpill UART wiring while unpowered.

**Optional command-only check.** The Arduino sketch is for an ESP32-S3 dedicated to the fixture. Flashing it replaces the current ESP32 application. Back up any application and configuration you intend to keep first. No need to install this sketch to use the desktop updater.

- Validate the module and transistor pinout before wiring. For a low-trigger 5 V module use an external NPN driver, never a direct GPIO-to-IN connection. The controller assumes GPIO4 high energizes the relay and opens a normally closed supply contact. The relay's low-voltage contact circuit must switch the sole supply to the Blackpill.
- Confirm the contact arrangement on the unpowered module and check switching with a meter without the target attached. Verify the switched rail falls and recovers under a test load. Remove other power paths, including SWD, UART and USB. Never use mains.
- Compile `bench/relay_controller/relay_controller.ino` for ESP32S3 Dev Module with USB CDC on boot disabled. Use the COM bridge at 115200 baud. Remove the RST-to-GND strap from the previous UART bridge setup before using the ESP32 processor.
- Only after validating the fixture, substitute its actual port and start with one unloaded cycle. Opening the COM port can reset the controller. One request asserts GPIO4 for two seconds, releases it, then waits ten seconds. The loop ignores malformed lines and starts no cycle on power-up. Never connect a second serial program at the same time.

```powershell
python tools/bench_run.py relay COM7 --armed --count 1
```

The limit is 20 cycles per invocation. Observe the target independently. A host interruption does not cancel a command already received. An unknown result requires inspection before retrying. A final readback cannot prove every intervening boot succeeded.

**Readback.** Power down, isolate the relay fixture and change to the ST-Link-only setup. Let the board boot and settle. With one ST-Link connected, run the command below using the exact expected signed package. A new boot can change recovery state. Record that reset.

```powershell
python tools/bench_run.py promotion Bootloader/Debug/uart-v7.signed
```

The check requires matching active bytes, both signed packages and confirmed health markers. Independent timing of the supply against an operation marker is required for claims about faults during an erase or programming pulse.

## Protecting an existing development key

The following optional command creates an encrypted copy in a new directory outside the repository. It requires an interactive terminal and checks the public key before writing. Keep the original until a restore has been demonstrated. The original remains unencrypted. Keep passwords out of arguments, logs and CI.

```powershell
python tools/protect_key.py "$HOME/BlackpillProtected" --source .bench-keys/development.pem
```

To sign a future update, use a fresh output filename, an actual matching binary and a version above the confirmed floor. Example for a board confirmed at v7:

```powershell
python tools/sign_image.py .build/firmware/App_Blink.bin .build/firmware/blink-v8.signed --version 8 --key "$HOME/BlackpillProtected/signing.pem" --encrypted --key-header Bootloader/Core/Inc/bench_public_key.h
python tools/verify_package.py .build/firmware/blink-v8.signed --current-version 7 --reference .build/firmware/App_Blink.bin
```

Omitting `--source` generates a different identity for a new lab board. The existing loader will reject it. Replacing a trust anchor can make stored recovery packages unusable. Never commit a private PEM. Encrypted PEM storage alone provides neither production key custody nor firmware confidentiality.
