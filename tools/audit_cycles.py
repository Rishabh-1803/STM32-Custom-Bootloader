"""Audit a cold-cycle log against two independent signed promotion readbacks."""
import argparse
import hashlib
import json
from pathlib import Path

from check_promotion import check
from observe_cycles import replay
from verify_recovery import load_key, PUBLIC_HEADER, verify_package


def audit(package, log, before, after, key):
    version, _ = verify_package(package, key)
    digest = hashlib.sha256(package).hexdigest()
    raw = log.read_bytes()
    rows = [json.loads(line) for line in raw.decode("utf-8").splitlines()]
    count = replay(rows, digest)
    if rows[0].get("version") != version or rows[0].get("interval_ms") != 20:
        raise ValueError("Wrong reference version or sample interval")
    summary = {"version": version, "reference_sha256": digest, "cycles": count,
               "log_sha256": hashlib.sha256(raw).hexdigest()}
    captures = {}
    for slot in ("active.bin", "candidate.bin", "backup.bin", "flags.bin"):
        if (before/slot).samefile(after/slot):
            raise ValueError("Use separate before and after readback files")
    for name, path in (("before", before), ("after", after)):
        check(package, key, capture=path)
        captures[name] = {slot: hashlib.sha256((path/slot).read_bytes()).hexdigest()
                          for slot in ("active.bin", "candidate.bin", "backup.bin", "flags.bin")}
    if captures["before"] != captures["after"]:
        raise ValueError("Recovery records or flags changed")
    summary["matched_sha256"] = captures["before"]
    summary["observations"] = [dict(index=r["index"], rail_low_samples=r["rail_low_samples"],
                                    blink_edges_ms=r["edges_ms"])
                               for r in rows if r["event"] == "accepted" and r["stage"] == "cycle"]
    summary["limits"] = ("Unsigned observations and selected SWD regions only. Acquisition order, "
                         "per-boot firmware identity and analog voltage are not attested.")
    return summary


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("package", "log", "before", "after", "output"):
        cli.add_argument(name, type=Path)
    args = cli.parse_args()
    try:
        report = audit(args.package.read_bytes(), args.log, args.before, args.after,
                       load_key(PUBLIC_HEADER))
        with args.output.open("x", encoding="utf-8") as out:
            print(json.dumps(report, indent=2), file=out)
        print("Matched", report["cycles"], "observed cycle(s) and both SWD readbacks.")
    except (ValueError, OSError, TypeError, KeyError) as exc:
        cli.exit(1, f"Stopped: {exc}\n")
