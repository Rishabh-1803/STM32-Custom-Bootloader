# STM32F411 Blackpill bootloader

Hold PA0 KEY through reset for USB CDC update mode. With KEY released the loader checks the active application's vectors and starts it. USART2 supports diagnostic echo. The signed staging check applies when persisting a USB candidate. Activation, authenticated boot of the active slot, rollback and anti-downgrade enforcement are pending.

| Region | Start | Capacity |
|---|---|---|
| Loader | 0x08000000 | 64 KiB |
| Active app | 0x08010000 | 320 KiB |
| Staging sector 7 | 0x08060000 | 128 KiB |

The current receiver buffers up to 16 KiB in SRAM. A signed package supports 16,304 payload bytes. Its little-endian header contains four ASCII bytes F411, the 32-bit application address, a positive 32-bit version and a 32-bit payload length. The 64-byte Ed25519 signature covers the 16-byte header and the entire payload. Sector 7 stores the signed package inside the existing STG1 readback record. Firmware verifies the package before unlocking flash. A rejected save preserves the previous candidate.

## Bench build and test

Build Bootloader in CubeIDE using Release. The unoptimized Debug configuration exceeds the 64 KiB partition. Build App_Blink separately. Program Bootloader/Release/Bootloader.elf over SWD with readback verification, preserving the app sector.

Install Python packages cryptography and pyserial. For host tests install GCC on PATH and run these commands from the repository root.

    python -B -m unittest discover -s tools
    python tools/sign_image.py App_Blink/Debug/App_Blink.bin Bootloader/Debug/blink-v1.signed --key .bench-keys/development.pem --version 1
    python tools/send_firmware.py COM8 Bootloader/Debug/blink-v1.signed --persist

Use the enumerated CDC port. The signer requires a fresh output filename. Only the public bench key is compiled into the loader. The matching private PEM is unencrypted and kept in the ignored .bench-keys directory on the development PC. Treat it as a disposable development credential. For another board, provision your own signing key, replace the public key and rebuild. Production key custody and provisioning require a separate release process.

The C verifier uses Monocypher 4.0.2 from LoupVaillant/Monocypher, including its optional Ed25519 implementation. Upstream license notices are retained in the four source and header files.
