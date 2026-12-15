# Detached F411 release signing

For the integrated [offline signing station and disposable demo](offline-station.md), start with the station guide. The commands below describe a separate workflow for external signers.

This is an offline handoff for the ordinary signed format. The desktop updater, build runner and release_station.py receive no private signing keys. Tests use temporary Ed25519 keys. They demonstrate host policy rotation, not device revocation, key custody or a production deployment. The encrypted bench profile still uses separate development tooling.

## Operator setup

On separately administered stations provision two different Ed25519 identities. Keep the firmware signer offline and limit access to its signing interface. The approver independently checks the reviewed build hash and target. Install an authenticated, operator-controlled policy on both stations. Do not accept policy files from build requests. Use these JSON fields.

| Field | Value |
| --- | --- |
| signer | Active release public key, 32 raw bytes as hex |
| approver | Independent approval public key, same encoding |
| retired | Array of retired public key hex strings |
| last_approved | Highest approved version as an integer, zero initially |

Provision a separate loader build with the selected release public key and independently verify its fingerprint. Keep the original development header intact for the station's bench-key exclusion check. The current Blackpill trusts only its development key. Changing this policy cannot replace a board's trust anchor.

## Separate loader build

Use a reviewed registry checkpoint on the offline station. Export only the release public key for the build host. Keep the database, signatures in progress and all private keys on their respective stations.

```powershell
python tools/release_registry.py station.db admin.pub $head audit --export-signer signer.pub
```

Independently confirm the 64-character lowercase SHA-256 fingerprint with the policy owner. On the build host, set `$fingerprint` from that trusted record. The following command needs the host dependencies and Arm GCC. Choose a new output directory outside the checkout.

```powershell
python tools/build_signer.py signer.pub $fingerprint "$HOME/BlackpillSignerBuild"
```

This creates a signed-only loader and a JSON record with the loader and public key hashes. It rejects a mismatched fingerprint and the development key. It uses a temporary header ahead of the development include directory. The binary must contain the selected public key and exclude the development key. This byte check supplements the host boot tests. It cannot prove correct behavior of a physical device.

The tool never opens a serial port or programs flash. Keep the current v10 board unchanged. A loader with a different key cannot use the existing v10 backup. Physical rotation is outside the single-board scope. Do not export a production registry to a build runner.

## Release procedure

Run each command from a reviewed checkout on the corresponding station. The example version is illustrative.

1. Build host runs `python tools/release_station.py prepare 11 App_Blink.bin request.bin`. Record the source commit, toolchain and independently verified binary hash.
2. Reviewer runs `python tools/release_station.py statement request.bin policy.json review.bin`. Check the displayed payload hash and version and the independently pinned signer fingerprint against the release record. Use the independent approver to sign the exact review.bin bytes with Ed25519, producing a raw 64-byte approval.sig.
3. The station operator reserves the exact request and approval in the registry below. Archive the new checkpoint independently. Export the reserved bytes from that checkpoint to approved.bin. Only one request may be pending at a time.
4. The isolated signer checks the request digest against the current reservation and signs only approved.bin using raw Ed25519 to produce firmware.sig. Restrict access to the signing interface and to the station's output directory. The standalone authorize command checks a signature but cannot reserve a version.
5. Run `python tools/release_station.py assemble approved.bin policy.json approval.sig firmware.sig release` with the reviewed policy snapshot. Both signatures must verify. Require a fresh output directory. Archive the request, trusted policy snapshot, release.signed and audit.json alongside operator identities, UTC time, review reference and signing service logs in an independently controlled append-only store.
6. Accept the exact release folder through the same registry before distribution. Keep unaccepted signatures in quarantine.

## Offline registry

Use a third Ed25519 identity for policy changes. Pin its 32-byte public key independently as admin.pub. Store that file, the registry, archives, signing inputs and outputs outside Git with restricted access. The registry contains readable firmware, including pending requests. Do not copy a production registry to a development PC or CI runner.

Use lowercase hex in the policy. Start with a new database only during first provisioning. In these PowerShell examples the policy operator reviews the statement and supplies a raw 64-byte detached Ed25519 signature over the exact statement bytes. The admin key stays on the policy signing system.

```powershell
python tools/release_registry.py station.db admin.pub genesis statement policy.json init.bin
# After independent review and signing of init.bin
python tools/release_registry.py station.db admin.pub genesis policy policy.json init.sig
```

Archive the printed checkpoint independently before proceeding. Set $head to that exact digest from the archive, never from a release submitter. Export a fresh policy as policy.json before preparing the approval. Place the registry in a trusted working directory, or use absolute paths.

```powershell
python tools/release_registry.py station.db admin.pub $head audit --export policy.json
# After review and approval
python tools/release_registry.py station.db admin.pub $head reserve request.bin approval.sig
# Set $reserved to the NEW checkpoint after independent archival
python tools/release_registry.py station.db admin.pub $reserved export-request approved.bin
# After detached signing and assembly
python tools/release_registry.py station.db admin.pub $reserved accept release
```

Reservation verifies the approval against the current policy and stores the exact bytes under a SQLite write lock. Replacing the original request file cannot change the export. A retry at the same checkpoint can only export the identical request to a fresh path. Acceptance requires a matching request and approval, and advances the approved version only after both signatures verify. Older histories remain readable. New acceptance requires a reservation.

A signed policy change invalidates any pending request permanently. Retire all exported copies before changing policy. Review the highest reserved version reported by the audit and use a higher version for the next request, even after cancellation. A canceled reservation at the maximum version exhausts this numbering scheme.

Use one authoritative registry. The check cannot prevent a separate signer, copied registry or previously exported file from being used outside this workflow. A deployed signing service must protect its key, restrict access and validate the current reservation at signing time.

Each successful change prints a new checkpoint. The tool rechecks previous events, policy signatures, signed packages and approvals under one SQLite write lock. Compare the printed hash against the independent record during audits. Archive a consistent database backup after closing the station, separately from the checkpoint. Never continue from an ambiguous commit, missing checkpoint or failed export. Stop distribution and reconcile records with the independent archive. A local hash chain alone cannot detect restoration of both database and checkpoint.

To rotate, prepare a policy with the current version floor and all previously retired keys plus every removed identity. Use the last archived checkpoint instead of genesis for both statement and policy. Use fresh filenames and a new admin signature. The signature binds the policy to that exact history. Export a new policy after archiving the resulting checkpoint. Retiring a station key has no effect on a deployed loader.

## Rotation and recovery

Pause distribution, record the last known good version and retire the affected public key on both stations. Provision a replacement with separate custody and require fresh authorization. For a compromised firmware key, quarantine old devices until trusted physical reprovisioning and rejection of the old signer are demonstrated. A compromised key cannot authenticate its own replacement safely. Restore policy and audit records from a trusted backup with independent review. Test a known good image, a retired signature and a stale approval before resuming.

Run `python -B -m unittest discover -s tools -p test_release_station.py -v` for the disposable-key rehearsal. Real approval enforcement, audited custody, lost-key recovery and on-device rotation were removed from scope in [#12](https://github.com/Rishabh-1803/STM32-Custom-Bootloader/issues/12).

Run `python -B -m unittest discover -s tools -p test_release_registry.py -v` to rehearse simultaneous submissions, policy changes and recovery from a database backup. The separate test_external_signer.py test uses OpenSSL 3 and throwaway keys in a temporary directory to exercise the complete command sequence. No production keys or devices are involved.


## Retired-key rehearsal

Run `python -B -m unittest discover -s tools -p test_host_boot.py -v`. Each host build uses a temporary signer and a different discarded identity. A higher-version candidate signed by the discarded key must fail even with both health markers present. The loader restores the current baseline. Replacing both records with the discarded image must prevent handoff without further flash writes. Both the ordinary and simulated version-floor paths run these checks. Real target reprovisioning, custody and device revocation are outside scope.

## Offline readback checks

Keep full 512 KiB captures private. They may include embedded transport keys. These commands only read local files. For an already promoted test application with both records and health flags present, use the independently archived loader hash and signer fingerprint.

```powershell
python tools/audit_flash.py promotion promoted.bin Bootloader.bin app.signed $loaderHash --signer signer.pub --fingerprint $fingerprint
python tools/audit_flash.py unchanged before.bin after.bin
```

The first command checks the loader slot, exact signed application and records, and both health words. It requires erased padding after a new loader. A blank-board baseline without a candidate cannot pass this promotion check. The second command compares every byte of two main-flash captures, including unused regions. Check the actual transfer response separately. Identical files alone cannot establish that a transfer occurred. Neither command reads OTP or option bytes.

The archived v10 development capture matched the 35,572-byte private loader. Sector 3 at 0x0800C000 was already populated before installation. Its SHA-256 stayed `1977cb7dd7def0b6ce7caf44686aaa8727d6b5d79f1cc41342aa5fb2f77a27a8` through installation and v10. Its original purpose is unknown. Replaying that archive requires `--bench` and `--bench-sector3-sha256` with this independent digest. The release signer mode forbids this exception.
