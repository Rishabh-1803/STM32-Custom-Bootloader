"""Offline Ed25519 signing station for the F411 signed-only release format."""
import argparse
from getpass import getpass, GetPassWarning
import os
from pathlib import Path
import secrets
import socket
import sqlite3
import struct
import sys
import tempfile
import warnings

from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
from cryptography.hazmat.primitives import serialization as pem
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

import release_registry as registry
import release_station as station
from sign_image import HEADER, TARGET
from verify_recovery import verify_package

GENESIS = "0" * 64
CHECKOUT = Path(__file__).resolve().parents[1]


def require_offline():
    # Deployment must supply the isolation. This is an additional configuration check.
    if sys.platform != "linux" or {n for _, n in socket.if_nameindex()} != {"lo"}:
        raise ValueError("Run inside the offline Linux station with loopback only")


def outside(path):
    path = path.resolve()
    if path.is_relative_to(CHECKOUT):
        raise ValueError("Keep station data outside the source checkout")
    return path


def private_write(path, data):
    with open(path, "xb", opener=lambda p, flags: os.open(p, flags, 0o600)) as stream:
        stream.write(data)


def public(key):
    return key.public_key().public_bytes_raw()


def unlock(path, password):
    sealed = path.read_bytes()
    if not sealed.startswith(b"-----BEGIN ENCRYPTED PRIVATE KEY-----"):
        raise ValueError("An encrypted PKCS#8 key is required")
    key = pem.load_pem_private_key(sealed, password=password)
    if not isinstance(key, Ed25519PrivateKey):
        raise ValueError("Expected an Ed25519 key")
    return key


def generate(folder, password):
    if len(password) < 16:
        raise ValueError("Use a passphrase of at least 16 bytes")
    key = Ed25519PrivateKey.generate()
    sealed = key.private_bytes(pem.Encoding.PEM, pem.PrivateFormat.PKCS8,
                               pem.BestAvailableEncryption(password))
    folder.mkdir(mode=0o700, exist_ok=False)
    private_write(folder/"key.pem", sealed)
    raw = public(key)
    if public(unlock(folder/"key.pem", password)) != raw:
        raise ValueError("Encrypted key readback failed")
    private_write(folder/"key.pub", raw)
    return raw


def change_policy(db, root, head, admin, signer, approver, initial_floor=None):
    if public(admin) != root:
        raise ValueError("Wrong policy administrator")
    new = dict(signer=signer.hex(), approver=approver.hex())
    if head == GENESIS:
        if initial_floor is None:
            raise ValueError("Specify the initial version floor")
        new.update(last_approved=initial_floor, retired=[])
    else:
        if initial_floor is not None:
            raise ValueError("Cannot reset the floor on rotation")
        _, ledger = registry.transact(db, root, head)
        old = ledger.policy
        retired = set(old["retired"])
        removed = {old[role] for role in new if new[role] != old[role]}
        if not removed:
            raise ValueError("Rotation must change an identity")
        new.update(last_approved=old["last_approved"], retired=sorted(retired | removed))
    msg = registry.statement(root, head, new)
    event = dict(kind="policy", policy=new, signature=admin.sign(msg).hex())
    return registry.transact(db, root, head, event)


def reserve(db, root, head, approver, message, version, payload_hash):
    _, ledger = registry.transact(db, root, head)
    if public(approver).hex() != ledger.policy["approver"]:
        raise ValueError("Wrong approval key")
    statement = station.authorization(message, ledger.policy)
    if (HEADER.unpack_from(message)[2] != version or
            station.digest(message[HEADER.size:]) != payload_hash):
        raise ValueError("Request differs from the independently reviewed build")
    if ledger.pending is not None or version <= ledger.reserved_version:
        raise ValueError("Pending request or consumed version")
    event = dict(kind="reserve", request=message.hex(), approval=approver.sign(statement).hex())
    return registry.transact(db, root, head, event)


def sign(db, root, head, signer):
    def issue(message, approval, policy):
        expected = station.approve_check(message, policy, approval)
        if expected.public_bytes_raw() != public(signer):
            raise ValueError("Wrong or retired firmware signer")
        signed, audit = station.assemble(message, policy, approval, signer.sign(message))
        return dict(kind="release", signed=signed.hex(), audit=audit)

    return registry.transact(db, root, head, create_release=issue)


def export(db, root, head, output):
    _, ledger = registry.transact(db, root, head)
    event = ledger.latest_release
    if event is None:
        raise ValueError("Checkpoint must end with an accepted release")
    data = bytes.fromhex(event["signed"])
    output.mkdir(mode=0o700, exist_ok=False)
    private_write(output/"audit.json", registry.canonical(event["audit"]))
    private_write(output/"checkpoint.txt", (head + "\n").encode("ascii"))
    private_write(output/"release.signed", data)
    return station.digest(data)


def demo():
    """Disposable host rehearsal. No caller key, application or registry is accepted."""
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        keys = []
        for name in ("admin", "approver", "signer", "replacement"):
            password = secrets.token_hex(24).encode()
            generate(folder/name, password)
            keys.append(unlock(folder/name/"key.pem", password))
        admin, reviewer, old, new = keys
        db, root = folder/"station.db", public(admin)
        head, _ = change_policy(db, root, GENESIS, admin, public(old), public(reviewer), 10)
        app = struct.pack("<II", 0x20020000, TARGET+9) + b"offline test"
        for version, signer in ((11, old), (12, new)):
            if version == 12:
                head, _ = change_policy(db, root, head, admin, public(new), public(reviewer))
            message = station.request(app, version)
            head, _ = reserve(db, root, head, reviewer, message, version, station.digest(app))
            if version == 12:
                try:
                    sign(db, root, head, old)
                except ValueError as exc:
                    if str(exc) != "Wrong or retired firmware signer":
                        raise
                    print("PASS retired signer refused")
                else:
                    raise ValueError("Retired signer accepted")
            head, _ = sign(db, root, head, signer)
            out = folder/str(version)
            export(db, root, head, out)
            data = (out/"release.signed").read_bytes()
            if verify_package(data, signer.public_key()) != (version, app):
                raise ValueError("Release readback failed")
            print("PASS approved and verified synthetic v" + str(version))
        copy = folder/"restored.db"
        private_write(copy, db.read_bytes())  # All transactions are closed.
        _, restored = registry.transact(copy, root, head)
        if restored.policy["last_approved"] != 12 or public(old).hex() not in restored.policy["retired"]:
            raise ValueError("Restored history mismatch")
        print("PASS restored audit history and retirement list")
    print("PASS disposable rehearsal complete. No device accessed.")


def status(head, ledger):
    print("Checkpoint", head)
    print("Last approved version", ledger.policy["last_approved"])
    print("Highest reserved version", ledger.reserved_version)
    print("Retired identities", len(ledger.policy["retired"]))
    if ledger.pending is not None:
        print("Pending request SHA-256", station.digest(ledger.pending))


def secret(prompt):
    with warnings.catch_warnings():
        warnings.simplefilter("error", GetPassWarning)
        return getpass(prompt).encode("utf-8")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="mode", required=True)
    commands.add_parser("demo", help="Portable rehearsal with temporary keys")
    commands.add_parser("keygen").add_argument("folder", type=Path)
    for command in ("policy", "approve", "sign", "audit", "export"):
        sub = commands.add_parser(command)
        sub.add_argument("db", type=Path)
        sub.add_argument("admin_public", type=Path)
        sub.add_argument("checkpoint", help="Independently archived digest, or genesis for setup")
        if command in ("policy", "approve", "sign"):
            sub.add_argument("key", type=Path, help="Encrypted PEM for this role")
        if command == "policy":
            sub.add_argument("signer_public", type=Path)
            sub.add_argument("approver_public", type=Path)
            sub.add_argument("--initial-floor", type=int)
        if command == "approve":
            sub.add_argument("request", type=Path)
            sub.add_argument("version", type=int)
            sub.add_argument("payload_sha256")
        if command == "export":
            sub.add_argument("output", type=Path)
    args = cli.parse_args()
    try:
        if args.mode == "demo":
            demo()
            return
        require_offline()
        os.umask(0o077)
        if args.mode == "keygen":
            password = secret("New passphrase: ")
            if password != secret("Repeat passphrase: "):
                raise ValueError("Passphrases differ")
            print("Public key SHA-256", station.digest(generate(outside(args.folder), password)))
            return
        root = args.admin_public.read_bytes()
        head = GENESIS if args.checkpoint == "genesis" else args.checkpoint
        db = outside(args.db)
        if args.mode == "export":
            print("Package SHA-256", export(db, root, head, outside(args.output)))
            return
        if args.mode == "audit":
            status(*registry.transact(db, root, head))
            return
        if args.mode == "policy":
            signer, reviewer = args.signer_public.read_bytes(), args.approver_public.read_bytes()
            print("Signer SHA-256", station.digest(signer))
            print("Approver SHA-256", station.digest(reviewer))
            if input("Verify both fingerprints independently. Type APPLY to proceed: ") != "APPLY":
                raise ValueError("Policy change cancelled")
        key = unlock(outside(args.key), secret("Role passphrase: "))
        if args.mode == "policy":
            result = change_policy(db, root, head, key, signer, reviewer, args.initial_floor)
        elif args.mode == "approve":
            result = reserve(db, root, head, key, args.request.read_bytes(),
                             args.version, args.payload_sha256)
        else:
            result = sign(db, root, head, key)
        status(*result)
    except (ValueError, OSError, KeyError, TypeError, EOFError, GetPassWarning,
            InvalidSignature, UnsupportedAlgorithm, sqlite3.Error) as exc:
        cli.exit(1, f"Stopped: {exc or 'signature or input validation failed'}\n")


if __name__ == "__main__":
    main()
