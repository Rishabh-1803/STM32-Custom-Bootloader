# Protected version floor experiment

The installed v10 loader and public releases still compare ordinary writable records. The opt-in F411_VERSION_FLOOR path runs only in the host tests. It has no default hardware implementation. Defining it without providing both storage functions must fail at link time.

## Protection boundary

Assume an attacker can erase or replay ordinary application, backup and candidate sectors across resets. Assume a trusted loader, immutable verification key, one signed payload per version and a separate trustworthy monotonic store. The experiment prevents execution below the committed version under those assumptions. It cannot ensure availability after record deletion, detect two distinct signed images with the same version, or prove application health against forged writable markers. A debugger capable of replacing the loader can bypass the policy. The current bench permits debug access.

## Storage contract

The design requires a provisioned nonzero floor matching the confirmed image. Never derive an initial value from writable slots at startup. The candidate for this board is a finite append-only OTP journal, subject to separate review of power loss, exhaustion, factory provisioning, record integrity and locking. See [ST RM0383, flash interface and OTP](https://www.st.com/resource/en/reference_manual/dm00119316-stm32f411xce-advanced-armbased-32bit-mcus-stmicroelectronics.pdf). No OTP addresses, programming routine or option-byte changes are included. No board has been provisioned. Ordinary factory reset must preserve the floor.

- floor_read returns success only for a trustworthy committed version. Zero or a read error stops boot and candidate replacement.
- floor_advance compares the expected prior version and durably commits the exact higher version. Reset must expose the previous or new committed value. A partial write cannot silently lower the floor. An implementation that can skip values needs its own recovery design.
- A signed record at the floor can rebuild a missing backup. A newer trial requires a confirmed baseline. Older records never authorize execution. If all recovery copies are lost, supply the exact floor version through the trusted recovery process.
- The loader verifies the promoted backup and installs the signed application before committing the new floor. It checks the committed value again. If interrupted after the copy, it can retry from the confirmed candidate without erasing the matching backup again.

## Rehearsal

Run `python -B -m unittest discover -s tools -p test_host_boot.py -v`. The C harness executes the same boot selection code with a simulated store and flash HAL. The two-record fixture covers six trial, five restoration and thirty protected promotion reset checkpoints. It also checks read errors, failed writes, false write success, replay of both slots, loss of backup, and reconstruction from the committed version. These counts apply only to the small host fixture.

Issue [#13](https://github.com/Rishabh-1803/STM32-Custom-Bootloader/issues/13) remains open for a reviewed hardware backend, protected provisioning and independent tests on a dedicated target. Do not program OTP or lock debugging on the development board as part of this rehearsal.
