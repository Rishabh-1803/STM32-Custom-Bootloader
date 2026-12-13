# Detached F411 release signing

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

## Release procedure

Run each command from a reviewed checkout on the corresponding station. The example version is illustrative.

1. Build host runs `python tools/release_station.py prepare 11 App_Blink.bin request.bin`. Record the source commit, toolchain and independently verified binary hash.
2. Reviewer runs `python tools/release_station.py statement request.bin policy.json review.bin`. Check the displayed payload hash and version and the independently pinned signer fingerprint against the release record. Use the independent approver to sign the exact review.bin bytes with Ed25519, producing a raw 64-byte approval.sig.
3. Isolated signer runs `python tools/release_station.py authorize request.bin policy.json approval.sig approved.bin`. Sign only the resulting approved.bin using the firmware key and raw Ed25519, producing firmware.sig. Ensure the signing interface cannot be called directly by request submitters. Keep the output directory private to prevent replacement between verification and signing.
4. Run `python tools/release_station.py assemble approved.bin policy.json approval.sig firmware.sig release`. Both signatures must verify. Require a fresh output directory. Archive the request, trusted policy snapshot, release.signed and audit.json alongside operator identities, UTC time, review reference and signing service logs in an independently controlled append-only store.
5. Accept the exact release folder in the registry below before distribution. Keep unaccepted signatures in quarantine. The registry serializes acceptance, but two copies of a signing station can still sign conflicting images. Enforce version reservation at the signing service and never reuse a version.

## Offline registry

Use a third Ed25519 identity for policy changes. Pin its 32-byte public key independently as admin.pub. Store that file, the registry, archives, signing inputs and outputs outside Git with restricted access. The registry includes readable signed firmware. Do not copy a production registry to a development PC or CI runner.

Use lowercase hex in the policy. Start with a new database only during first provisioning. In these PowerShell examples the policy operator reviews the statement and supplies a raw 64-byte detached Ed25519 signature over the exact statement bytes. The admin key stays on the policy signing system.

```powershell
python tools/release_registry.py station.db admin.pub genesis statement policy.json init.bin
# After independent review and signing of init.bin
python tools/release_registry.py station.db admin.pub genesis policy policy.json init.sig
```

Archive the printed checkpoint independently before proceeding. Set $head to that exact digest from the archive, never from a release submitter. Export a fresh policy for the signing procedure above. Place the registry in a trusted working directory, or use absolute paths.

```powershell
python tools/release_registry.py station.db admin.pub $head audit --export active.json
# Use active.json as the station policy through assembly
python tools/release_registry.py station.db admin.pub $head accept release
```

Each successful change prints a new checkpoint. The tool rechecks previous events, policy signatures, signed packages and approvals under one SQLite write lock. Compare the printed hash against the independent record during audits. Archive a consistent database backup after closing the station, separately from the checkpoint. Never continue from an ambiguous commit, missing checkpoint or failed export. Stop distribution and reconcile records with the independent archive. A local hash chain alone cannot detect restoration of both database and checkpoint.

To rotate, prepare a policy with the current version floor and all previously retired keys plus every removed identity. Use the last archived checkpoint instead of genesis for both statement and policy. Use fresh filenames and a new admin signature. The signature binds the policy to that exact history. Export a new policy after archiving the resulting checkpoint. Retiring a station key has no effect on a deployed loader.

## Rotation and recovery

Pause distribution, record the last known good version and retire the affected public key on both stations. Provision a replacement with separate custody and require fresh authorization. For a compromised firmware key, quarantine old devices until trusted physical reprovisioning and rejection of the old signer are demonstrated. A compromised key cannot authenticate its own replacement safely. Restore policy and audit records from a trusted backup with independent review. Test a known good image, a retired signature and a stale approval before resuming.

Run `python -B -m unittest discover -s tools -p test_release_station.py -v` for the disposable-key rehearsal. Real approval enforcement, audited custody, lost-key recovery and on-device rotation remain open in [#12](https://github.com/Rishabh-1803/STM32-Custom-Bootloader/issues/12).

Run `python -B -m unittest discover -s tools -p test_release_registry.py -v` to rehearse simultaneous submissions, policy changes and recovery from a database backup. The separate test_external_signer.py test uses OpenSSL 3 and throwaway keys in a temporary directory to exercise the complete command sequence. No production keys or devices are involved.
