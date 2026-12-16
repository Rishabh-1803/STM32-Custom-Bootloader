# Secure Bootloader project handoff

## Final scope

The [single-board scope](docs/final-scope.md) is complete. Encrypted USB updates reached v10 on the Blackpill. The [relay test](docs/relay-v10.md) recorded six successful cold starts and detected a missing heartbeat. The signing and version-floor experiments run offline. No further wiring, relay tests, key replacement or permanent provisioning is required.

Run `python -B -m unittest discover -s tools` for software verification. The [final v0.3.0 release](https://github.com/Rishabh-1803/STM32-Custom-Bootloader/releases/tag/v0.3.0) includes the Windows updater and a signed v7 demo for a blank board. Leave the private v10 installation in place.

The final addition is the [offline signing station](docs/offline-station.md). Its portable rehearsal uses encrypted disposable identities. A separate network-disabled container run passed. All 80 local tests passed. No permanent credentials were created for the operator and no hardware changes are pending.

The dated notes below are historical. Use the checklist above for current scope, boot addresses and status.

Snapshot reviewed 2026-11-18 at local main ad9c99b. Start a new session by reading this note, README.md, git status -sb, git diff and recent git log. Check current source and build outputs before relying on this snapshot. Update the note when the owner confirms a decision or hardware result.

## Historical baseline before the November bring-up changes

README.md describes a custom STM32F411CEU6 WeAct Blackpill loader, ST-Link V2, UART/YMODEM updates, flash programming and CRC32 verification. Treat the README feature list as design intent. App_Blink is a separate executable used to observe application entry and interrupt-driven timing. Both projects use CubeMX-generated STM32 HAL code.

- App_Blink/STM32F411CEUX_FLASH.ld places the application at 0x08004000 with 496 KiB available. The documented loader budget is 16 KiB.
- Bootloader/STM32F411CEUX_FLASH.ld permits 512 KiB. The existing local Bootloader.map places .text at 0x08000198 with size 0x7ea0 and .data initializers at 0x080080a8. This particular build overlaps the app. Build freshness and on-board contents are unknown.
- Bootloader/Core/Src/main.c selects a boot path using the button, checks a mask on the initial stack pointer, deinitializes clocks, stops SysTick, masks interrupts, switches MSP and VTOR and calls the application's reset handler. App_Blink/Core/Src/main.c explicitly sets VTOR, enables interrupts and toggles its LED every 1000 ms.
- Local edits after ad9c99b include USART2 at 115200 on PA2/PA3 and USB CDC middleware. CDC receive sets a flag consumed in the button-held path. A one-byte UART receive is armed. End-to-end reception, image verification, flash writes and power-loss recovery are unverified. Preserve the owner's in-progress edits.
- Hardware tests, installed binary version and toolchain version used to produce the map have not been independently verified.

## Observed workflow

Origin is https://github.com/Rishabh-1803/STM32-Custom-Bootloader. Local main and cached origin/main pointed at ad9c99b during review. Eleven commits across Aug 18, 19 and 25. Small plain-English milestone subjects, including board setup, app relocation and blink, loader jump, binary generation and IRQ correction. Generated scaffolding lands alongside project configuration. No merge commits or local tags observed. Branch, PR and commit approval preferences remain open.

## Current working tree and owner decisions, November 18

The owner wants both physical USART2 and native USB CDC as firmware transports, unattended return to the previous confirmed image following failure (including corruption and interrupted updates), and a portfolio project with industry-style evidence. No college rubric. Owner handles bench testing with exact instructions. Assistant owns implementation, batches, GitHub workflow, interview Markdown and approximately two LinkedIn posts using actual bench photos. Communicate real contributions accurately. Authorship uses the existing Git identity. A confirmed hardware baseline is pending.

The first test batch assigns 64 KiB to the loader and links the diagnostic application at 0x08010000. The loader samples active-low PA0 during startup before configuring the PLL or communications. A pressed key or implausible application vectors select diagnostics until reset. USB RX toggles PC13. USART2 echoes each byte and toggles PC13 at 115200 8N1. Firmware transfer, signed image acceptance, trial confirmation and rollback are future milestones. The 448 KiB diagnostic application region is provisional, pending staging and metadata design.

Local CubeIDE is 2.1.1. CubeProgrammer 2.23.0 enumerated no ST-Link. Source diff whitespace check passed. Forced builds via make and direct GCC invocation encountered Windows error 623 in this session. Existing Debug binaries are stale until rebuilt. Managed checkout permits source edits but Git ref creation failed. No branch, commit, push or bench result for this batch.

Next: obtain clean build logs, map origins, board revision/crystal, backup and programming verification, cold boot result, USB receive and UART echo results. Use these as evidence before a bring-up post. Reserve a second post for measured rollback and power-interruption results. Capture wiring, terminal and board photos. Final interview guide should document architecture, constraints, rejected alternatives, test evidence and personal contributions.
## December 10 bench evidence and host sender

Owner verified ST-Link SWD at 950 kHz, device ID 0x431 Rev A, 512 KiB. Desktop backup Blackpill-before-bringup-20261210-174544.bin was read successfully (524288 bytes). Verified ELF writes: loader 32.62 KB at 0x08000000 and blink app 10.14 KB at 0x08010000. Native USB COM8 accepted A/B and owner observed PC13 change. COM numbers varied during the session. Physical USART2 echo and standalone power-cycle blink remain unreported.

tools/send_firmware.py implements single-file YMODEM-CRC sending for either serial transport. Host protocol tests run with python -B -m unittest discover -s tools. Hardware use requires pyserial and a future device-side YMODEM receiver. Current diagnostic firmware only toggles the LED or echoes bytes. Next integrate and test the receiver with a bounded staging area, then implement power-loss recovery and trial confirmation. No on-board update or rollback result yet.

Owner has no 3.3 V USB-to-TTL adapter. Defer the physical USART2 echo test and continue over native USB CDC. The next bench check is a USB-only cold start with KEY released and ST-Link disconnected.
December 10 cold-boot PASS (owner observation): With only native USB power after the cold-start procedure, PC13 blinks every second. Standalone application handoff and native USB diagnostics are both bench-confirmed. Current local reference App_Blink.bin: 10380 bytes, SHA-256 AB29CC25FF5F28E3150BA09A6E05DDF5702085F5331B2A96B81F2BCC816BB721. Next milestone: receive this file over USB into staging and verify its contents while preserving the working application.

## GitHub project and receiver development

Board: https://github.com/users/Rishabh-1803/projects/3/views/1
Issues #1 through #7 cover board bring-up, USB reception, flash staging, authentication, trial boot and recovery, release evidence, and deferred UART qualification. Issue #1 is Done and #2 is In Progress. The portable C frame validator checks exact length, block-number complement and CRC-16 on both YMODEM frame sizes. Four host tests passed. USB stream assembly, sequence handling and device transfer remain open under #2.

## USB RAM staging bench check

The diagnostic receiver now retains one image of up to 16,384 bytes in SRAM and calculates CRC32 over the retained bytes after the final YMODEM frame. Reset discards the transfer. Seven host tests passed, including capacity rejection and recovery. The production sender/receiver host harness returned CRC32 9B8AE0B3 for the 10,380-byte reference App_Blink.bin. Device verification is pending. CubeIDE headless configuration failed in the managed session and the ARM compiler failed to launch with Windows error 623.

Rebuild Bootloader/Debug in CubeIDE and check that ymodem_frame.c and ymodem_receiver.c appear in the build log. After a successful link, program only the new loader ELF using sector erase, preserving the app at 0x08010000. Hold KEY through reset, release it and identify the native USB CDC port. From the repository root use the following PowerShell commands, replacing COMx with that port.

    python -m pip install pyserial
    python tools/send_firmware.py COMx App_Blink/Debug/App_Blink.bin

Expected for the reference binary: USB transfer verified: CRC32 9B8AE0B3 10380. Reset with KEY released and check for the original one-second blink. Record the actual terminal result and blink observation. Persistent flash staging and activation are pending milestones.

December 11 hardware PASS: CubeProgrammer verified the loader at 0x08000000 after erasing sectors 0–2. On native USB COM8, the owner ran tools/send_firmware.py with App_Blink/Debug/App_Blink.bin. The sender verified the board response: CRC32 9B8AE0B3, 10380 bytes. This qualifies the reference-image transfer into SRAM. Reset-to-blink after this transfer remains to be observed.

December 11: owner confirmed blink after the RAM transfer and reset. Next loader built with SaveCandidate, programmed and verified in sectors 0–2 at 12:07. App allocation now ends before 0x08060000. The optional --persist command erases sector 7 after transfer, copies up to 16 KiB at 0x08060010, checks readback, and writes length, CRC and the STG1 marker last. Board save and independent readback after reset are pending. For the first bench save verify sector 7 is available for erasure.

December 11 persistent staging PASS. Owner's --persist run reported SAVED and CRC32 9B8AE0B3 for 10,380 bytes. A separate desktop PowerShell CubeProgrammer session reset the MCU via SWD, uploaded 10,396 bytes from 0x08060000, and reset again. Header marker, length and CRC matched. The entire payload matched App_Blink.bin byte-for-byte; SHA-256 AB29CC25FF5F28E3150BA09A6E05DDF5702085F5331B2A96B81F2BCC816BB721. Power loss during a write, authenticated activation and rollback remain untested.

December 11 authentication milestone: signed package verification gates P before flash unlock. Eight host tests pass, including verification with the production C code, wrong-key, tampering, truncation and signed wrong-target cases. CubeIDE Release linked successfully; Debug overflows with the verifier. CubeProgrammer verified the Release loader and reset the board. Bench public key is tracked in source and the ignored private development PEM stays local. This change gates candidate storage only; active boot still uses vector checks.

Signed staging bench PASS: USB accepted the 10460-byte signed package (CRC32 C7303CA5). A subsequent unsigned submission received no save confirmation. Independent SWD readback after reset verified the original signed package byte-for-byte, with intact STG1 header and CRC.

December 11 activation bench: SWD verified sector 6 was blank before programming the new loader. After provisioning, backup v1 matched the signed package. SWD supplied signed v2 and v3 candidate records for this boot-path test. Trial and health markers appeared for v2 and the complete promoted backup matched. The non-confirming v3 ran from sector 4 (full payload readback matched). Following reset, active bytes matched v2 in full. Physical power interruption and automatic watchdog reset of a hung trial remain pending.

Watchdog bench PASS. A signed v4 reset handler containing an infinite loop failed to confirm. After 16 seconds without an external reset, hot-plug SWD showed TRIED, an erased health word, RCC_CSR 0x3E000000 (IWDG reset flag set) and the complete restored v2 payload. A healthy signed v5 then confirmed, restarted and was promoted; all 6580 bytes of its sector 6 record matched. These tests staged fixtures via SWD. Physical power removal during flash operations remains unqualified.
