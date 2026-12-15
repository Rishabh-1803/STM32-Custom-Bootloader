"""Serialize signed F411 releases on one offline station with external checkpoints."""
import argparse
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from release_station import approve_check, assemble, digest, policy_keys
from sign_image import HEADER
from verify_recovery import PUBLIC_HEADER, load_key

DOMAIN = b"F411-POLICY-v1\0"


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def unique(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("Duplicate JSON field")
    return data


def read_json(path):
    return json.loads(path.read_bytes(), object_pairs_hook=unique)


def validate(policy, root):
    if set(policy) != {"signer", "approver", "retired", "last_approved"}:
        raise ValueError("Unexpected policy fields")
    if type(policy["last_approved"]) is not int or not 0 <= policy["last_approved"] < 2**32:
        raise ValueError("Invalid version floor")
    retired = policy["retired"]
    if not isinstance(retired, list) or len(set(retired)) != len(retired):
        raise ValueError("Invalid retirement list")
    for value in [policy["signer"], policy["approver"], *retired]:
        if len(value) != 64 or bytes.fromhex(value).hex() != value or value == root.hex():
            raise ValueError("Expected distinct canonical keys and a separate policy root")
    if load_key(PUBLIC_HEADER).public_bytes_raw() == root:
        raise ValueError("Development policy root forbidden")
    policy_keys(policy)


def statement(root, previous, policy):
    validate(policy, root)
    Ed25519PublicKey.from_public_bytes(root)
    if len(previous) != 64 or len(bytes.fromhex(previous)) != 32:
        raise ValueError("Invalid previous checkpoint")
    return DOMAIN + root + bytes.fromhex(previous) + canonical(policy)


def apply(root, previous, policy, event):
    if event["kind"] == "policy":
        updated = event["policy"]
        msg = statement(root, previous, updated)
        Ed25519PublicKey.from_public_bytes(root).verify(bytes.fromhex(event["signature"]), msg)
        if policy is not None:
            if policy["last_approved"] != updated["last_approved"]:
                raise ValueError("Rotation cannot change the version")
            retired = set(policy["retired"])
            retired.update(policy[k] for k in ("signer", "approver") if policy[k] != updated[k])
            if not retired.issubset(updated["retired"]):
                raise ValueError("Removed keys must remain retired")
        return updated
    if event["kind"] != "release" or policy is None:
        raise ValueError("Missing trusted policy")
    data = bytes.fromhex(event["signed"])
    approval = bytes.fromhex(event["audit"]["approval_hex"])
    _, audit = assemble(data[:-64], policy, approval, data[-64:])
    if canonical(audit) != canonical(event["audit"]):
        raise ValueError("Release audit mismatch")
    return dict(policy, last_approved=audit["version"])


@dataclass
class Ledger:
    policy: dict | None = None
    reserved_version: int = 0
    pending: bytes | None = None
    approval: bytes | None = None
    latest_release: dict | None = None

    def record(self, root, head, event, *, replay=False):
        self.latest_release = None
        if event["kind"] == "reserve":
            if self.policy is None or self.pending is not None:
                raise ValueError("Need active policy and no pending request")
            request = bytes.fromhex(event["request"])
            approval = bytes.fromhex(event["approval"])
            approve_check(request, self.policy, approval)
            version = HEADER.unpack_from(request)[2]
            if version <= self.reserved_version:
                raise ValueError("Version already reserved or retired")
            self.pending, self.approval = request, approval
            self.reserved_version = version
            return

        updated = apply(root, head, self.policy, event)
        if event["kind"] == "release":
            # Old checkpoints predate reservations. Never append an unreserved release.
            if self.pending is None:
                if not replay or self.reserved_version:
                    raise ValueError("No pending reservation")
            elif (bytes.fromhex(event["signed"])[:-64] != self.pending or
                  bytes.fromhex(event["audit"]["approval_hex"]) != self.approval):
                raise ValueError("Release does not match reserved request and approval")
            self.latest_release = event
        # A signed policy change cancels any pending request without freeing its version.
        self.policy = updated
        self.pending = self.approval = None


def transact(db, root, expected, event=None, *, create_release=None):
    if create_release is not None and event is not None:
        raise ValueError("Choose a single operation")
    # Use mode=rw for existing histories. A missing database must never reset the floor.
    empty = "0"*64
    if expected == empty and event and event["kind"] == "policy":
        apply(root, empty, None, event)
        db.touch(exist_ok=False, mode=0o600)
        initial = True
    else:
        initial = False
    with closing(sqlite3.connect(db.resolve().as_uri()+"?mode=rw", uri=True)) as conn:
        conn.execute("BEGIN IMMEDIATE")
        if initial:
            conn.execute("CREATE TABLE events (seq INTEGER PRIMARY KEY, body TEXT NOT NULL)")
        head, ledger, last = empty, Ledger(), 0
        for seq, body in conn.execute("SELECT seq, body FROM events ORDER BY seq"):
            row = json.loads(body, object_pairs_hook=unique)
            if seq != last+1 or row["previous"] != head or row["seq"] != seq:
                raise ValueError("Broken audit chain")
            ledger.record(root, head, row["event"], replay=True)
            head = digest(canonical(row))
            last = seq
        if head != expected or (not initial and ledger.policy is None):
            raise ValueError("Checkpoint mismatch. Stop and check the independent archive.")
        if create_release is not None:
            # Keep the write lock from the checkpoint check through signing and commit.
            if ledger.pending is None:
                raise ValueError("No pending reservation")
            event = create_release(ledger.pending, ledger.approval, ledger.policy)
            if event["kind"] != "release":
                raise ValueError("Expected a signed release")
        if event:
            ledger.record(root, head, event)
            row = dict(previous=head, event=event, seq=last+1,
                       utc=datetime.now(timezone.utc).isoformat())
            conn.execute("INSERT INTO events VALUES (?,?)", (row["seq"], canonical(row).decode()))
            head = digest(canonical(row))
        conn.commit()
        return head, ledger


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("registry", type=Path)
    cli.add_argument("root", type=Path, help="Pinned raw 32-byte Ed25519 public key")
    cli.add_argument("checkpoint", help="Last independently archived digest, or genesis")
    sub = cli.add_subparsers(dest="mode", required=True)
    for mode in ("statement", "policy"):
        cmd = sub.add_parser(mode)
        cmd.add_argument("policy", type=Path)
        cmd.add_argument("file", type=Path, help="Statement output or detached signature input")
    reserve = sub.add_parser("reserve")
    reserve.add_argument("request", type=Path)
    reserve.add_argument("approval", type=Path)
    sub.add_parser("export-request").add_argument("output", type=Path)
    sub.add_parser("accept").add_argument("release", type=Path)
    audit = sub.add_parser("audit")
    audit.add_argument("--export", type=Path)
    audit.add_argument("--export-signer", type=Path, help="Current raw public key for a separate loader build")
    args = cli.parse_args()
    try:
        root = args.root.read_bytes()
        head = "0"*64 if args.checkpoint == "genesis" else args.checkpoint
        event = None
        if args.mode == "statement":
            msg = statement(root, head, read_json(args.policy))
            with args.file.open("xb") as f:
                f.write(msg)
            print("Review policy statement SHA-256", digest(msg))
            return
        if args.mode == "policy":
            event = dict(kind="policy", policy=read_json(args.policy),
                         signature=args.file.read_bytes().hex())
        if args.mode == "reserve":
            event = dict(kind="reserve", request=args.request.read_bytes().hex(),
                         approval=args.approval.read_bytes().hex())
        if args.mode == "accept":
            event = dict(kind="release", signed=(args.release/"release.signed").read_bytes().hex(),
                         audit=read_json(args.release/"audit.json"))
        head, ledger = transact(args.registry, root, head, event)
        current = ledger.policy
        print("Checkpoint", head)
        print("Last approved version", current["last_approved"])
        if ledger.reserved_version:
            print("Highest reserved version", ledger.reserved_version)
        if ledger.pending is not None:
            print("Pending request SHA-256", digest(ledger.pending))
        if args.mode == "export-request":
            if ledger.pending is None:
                raise ValueError("No pending reservation")
            with args.output.open("xb") as f:
                f.write(ledger.pending)
        if args.mode == "audit" and args.export_signer:
            public = bytes.fromhex(current["signer"])
            with args.export_signer.open("xb") as f:
                f.write(public)
            print("Signer SHA-256", digest(public))
        if args.mode == "audit" and args.export:
            with args.export.open("xb") as f:
                f.write(canonical(current))
    except (ValueError, TypeError, KeyError, OSError, sqlite3.Error, InvalidSignature) as exc:
        cli.exit(1, f"Stopped: {exc or 'invalid signature'}\n")


if __name__ == "__main__":
    main()
