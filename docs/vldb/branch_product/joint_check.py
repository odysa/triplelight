"""Challenge paired counters against frozen projected masks without opening the source graph."""

import argparse
from fractions import Fraction
from pathlib import Path

from . import assignments, branch_scan, coefficients, conditional, diagnosis, frontier, pair_envelope
from audit_pack import uint
from factor_compressed_receipts import read
from factor_compressed_trials import order
from factor_diagnostic import encoded, write
from factor_scope import digest, require


def challenge(profile, first, second):
    """Every check is necessary only. Preserve uncovered and failed cases."""
    x, y = first.get("value"), second.get("value")
    left, right = first.get("weights"), second.get("weights")
    summary = dict(status=[first["status"], second["status"]], counts=[x, y],
                   coefficients=[left is not None, right is not None])
    if x is not None and y is not None:
        summary.update(inside=frontier.contains(profile.vertices(), (x, y)),
                       ratio=str(Fraction(y, x)) if x else None)
    if left is not None and right is not None:
        require(x is not None and y is not None)
        k = len(profile.short).bit_length() - 1
        for i, (weights, scalar) in enumerate(((left, x), (right, y))):
            require(scalar == coefficients.counted(weights, (profile.edges,) * (k + i)))
        summary["constraints"] = conditional.assessment(profile, left, right)
    return summary


def native(folder, i, mode, job, reference):
    raw = folder / f"{i:03}.json"
    if reference["blocked"]:
        require(not raw.exists())
        return dict(status="blocked_" + reference["blocked"])
    packet = read(raw)
    require(packet["query"] == digest(job.query) and packet["mode"] == mode)
    row = dict(status=packet["reply"]["status"])
    if row["status"] != "ok":
        return row
    if packet["shutdown"] != "complete":
        return dict(status="shutdown_" + packet["shutdown"])
    value = diagnosis.scalar(bytes.fromhex(packet["body"]))
    size = packet["reply"].get("id_rows")
    if value is None or not uint(size) or size != 1:
        return dict(status="invalid_scalar")
    row["value"] = value
    if mode != "chains":
        return row
    try:
        status, fields = coefficients.decode((folder / f"{i:03}" / "trace").read_bytes(), job, mode)
    except (ValueError, UnicodeError):
        return dict(row, status="invalid_trace")
    if status != "accepted":
        return dict(row, status=status)
    if fields.total() != value:
        return dict(row, status="different_scalar")
    return dict(row, weights=fields.coefficients, masks=fields.projected, tails=fields.tails)


def compare(keys, profile, rows):
    require(set(keys) == set(rows))
    matched = []
    for key, cells in zip(keys, (profile.short, profile.long), strict=True):
        item = rows[key]
        if "masks" in item:
            if item["masks"] != cells or set(item["tails"]) != {profile.edges}:
                item = dict(status="different_projection", value=item["value"])
        matched.append(item)
    return challenge(profile, *matched)


def observe(checkout, prior, folder, schedule, profile, keys):
    report = diagnosis.report(checkout, folder, schedule, prior)
    groups = assignments.jobs(checkout)
    modes = assignments.STAGES["multiple"]
    inputs = {m: {} for m in modes}
    for i, (_, mode, job) in enumerate(order(groups["multiple"], modes)):
        inputs[mode][job.key] = native(folder / "multiple", i, mode, job, report["manifest"]["phases"]["multiple"])
    return report, {mode: compare(keys, profile, rows) for mode, rows in inputs.items()}


def independent(checkout, prior, folder, profile, keys):
    report, answers = branch_scan.checked(checkout, prior, folder)
    counts = branch_scan.certified(report, answers)
    choices = {}
    for key in keys:
        result = answers[key]
        choices[key] = dict(status=result.status, value=counts.get(key), weights=result.coefficients)
    return report, dict(independent=compare(keys, profile, choices))


def audit(args):
    evidence = pair_envelope.report(args.checkout, args.prior)
    envelope = diagnosis.RESULTS / "envelope.json"
    require(envelope.read_bytes() == encoded(evidence))
    keys, _, _, rows, t = pair_envelope.pair(args.checkout, args.prior)
    masks = tuple(tuple(rows[key]["cells"]) for key in keys)
    profile = frontier.Profile(*masks, t, int(t > 0))
    if args.schedule:
        report, comparisons = observe(args.checkout, args.prior, args.folder, args.schedule, profile, keys)
    else:
        report, comparisons = independent(args.checkout, args.prior, args.folder, profile, keys)
    require(args.receipt.read_bytes() == encoded(report))
    return dict(envelope=digest(envelope.read_bytes()), receipt=digest(args.receipt.read_bytes()),
                checks=comparisons)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("checkout", "prior", "folder", "receipt", "output"):
        parser.add_argument(option, type=Path)
    parser.add_argument("--schedule", type=Path, help="required only for the native receipt")
    opts = parser.parse_args()
    write(opts.output, audit(opts))
