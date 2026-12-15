# Blackpill desktop updater

Use this procedure with the STM32F411 bench bootloader and its compiled development public key. The updater runs offline until you select a transfer. It cannot discover the installed version, select a safe target automatically or prove a trial boot succeeded.

## Start on Windows

From the repository root, use Python 3.10+ with Tk installed.

```powershell
python -m pip install pyserial "cryptography>=40"
python tools/desktop_updater.py
```

Alternatively download the artifact from the [Windows workflow](https://github.com/Rishabh-1803/STM32-Custom-Bootloader/actions/workflows/desktop.yml). Extract the ZIP. Compare the output of `Get-FileHash .\BlackpillUpdater.exe -Algorithm SHA256` to the hash on the same run's summary. Run the executable only from a trusted build. This is an unsigned Windows development build. The bundled key is public. Build again after changing the board's trust anchor.

## Five-minute demonstration

1. With the board disconnected, choose a signed file made for this loader. The local lab copy is `Bootloader/Debug/uart-v7.signed`. It is not distributed in the repository. Leave **Confirmed version** blank for an offline check of an existing package. Read the version, length and hashes in the log.
2. Enter 7 and verify that same v7 file again. The updater should refuse it as an upgrade. Clear the field before a RAM-only test. No serial port is needed for these checks.
3. For a USB test, disconnect the ST-Link and UART wiring while unpowered. Connect the Blackpill directly with a data-capable USB cable. Hold KEY, tap RESET, then release KEY. Select **USB CDC**, refresh and choose the newly enumerated port. For UART use the [separately documented bridge setup](usart2.md), choose **UART** and use the bridge port. Port numbers can change.
4. Choose **Test in RAM**. Check the log for the board's matching CRC32 and length. The progress bar counts acknowledged payload bytes. Wait for the final result even at 100%. RAM testing sends no flash-save request.
5. Save the log. With KEY released, reset to return to the confirmed application. Record the blink behavior.

## Test an actual upgrade

Use an already provisioned board. Verify the last confirmed version by readback. Build and sign a strictly newer application as in the [build instructions](../README.md#automated-builds-and-offline-verification). Use a known-good blink image with health confirmation. Keep the development key private. Never use the firmware artifact alone as a signed package.

Enter update mode as above, choose the new signed file, enter the actual confirmed version and select the port. Press **Stage to flash**, check the target and version, then confirm. The updater verifies the same bytes that it sends. Wait for the board's SAVED response before resetting. A timeout after the save request leaves the result unknown. Inspect the staged record before repeating the operation.

Release KEY, tap RESET and wait for the application's health check and automatic promotion reset. Allow at least eight seconds for the bench blink application. Record any unexpected reset or hang. On a powered-down board change to ST-Link-only wiring, then power up and let boot complete. This adds a reset, so the readback establishes the final state only.

With one ST-Link connected and other debug sessions closed, run the following example using the **exact** signed file sent. The tool reads only. It needs STM32CubeProgrammer CLI on PATH or at its default Windows location. Supply `--cli` for another installation.

```powershell
python tools/check_promotion.py .build/firmware/blink-v8.signed
```

Success requires the active image to match the authenticated payload, both signed slots to contain the chosen package and the tried and healthy flags to be set. Save the four files in the reported directory. To repeat the check without hardware, add `--capture <directory>`. For rollback use [the separate verifier](bench-and-interview.md).

## Evidence to keep

| Check | Record |
|---|---|
| Source and build | Git commit, artifact name and executable SHA-256 |
| Offline verification | Package version, package hash and expected rejection for same version |
| USB and UART | Separate saved logs for each physical transport |
| Promotion | Exact signed package, SWD files, version, health markers and observation after reset |
| Fault recovery | Pre-fault state, trigger timing and post-boot readback |

The automated suite uses synthetic serial replies and modelled flash for the desktop and recovery paths. The original command-line bench results are separate evidence. The USB RAM bench exercised the desktop transfer path with v7 and encrypted v8. The [v10 relay run](relay-v10.md) used live SWD readbacks. A complete interactive desktop installation remains unverified. Timed power interruption during erase or a programming pulse requires independent measurement of the supply against an operation marker. See [issue 6](https://github.com/Rishabh-1803/STM32-Custom-Bootloader/issues/6).
