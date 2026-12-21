"""Pay each announced reader price before consuming it on a shared cursor."""

import credit


SCHEDULES = ("funded",)


def measure(report):
    service = report["meter"]["service"]
    if report["meter"]["sliced"] or set(report.get("funding", {})) != {"left", "right"}:
        raise ValueError("inactive funded execution")
    for name in ("left", "right"):
        side = report[name]
        calls = report[f"{name}_units"]
        pending = report["funding"][name]
        partial = side["expanded"] - calls["completed"]
        units = calls["count"]
        if (
            side["expansion"] + pending != service
            or not 0 <= partial <= side["classes"]
            or pending > 24 * partial
            or calls["residual"]
            or not 0 <= calls["largest"] <= 24
            or not calls["largest"] <= calls["allowance"] <= side["expansion"]
            or calls["allowance"] > calls["largest"] * side["classes"]
            or units < side["expanded"]
            or side["expansion"] > units * calls["largest"]
            or any(v % 8 for v in (pending, calls["largest"], side["expansion"]))
        ):
            raise ValueError("invalid funding ledger")
    return dict(
        paid=credit.work(report),
        lower=service,
        pending=sum(report["funding"].values()),
        polls=sum(report[f"{side}_units"]["count"] for side in ("left", "right")),
    )


def compare(initial, extra, new):
    existing = credit.compare(initial, extra)
    if any(
        initial[key] != new[key]
        for key in ("name", "packet", "source", "image", "bytes")
    ):
        raise ValueError("different source or layout")
    scalar, proof = (
        new["cases"][f"funded_{kind}"]["counters"] for kind in ("cache", "product")
    )
    paid = measure(scalar)
    reference = initial["cases"]["forward_product"]["counters"]
    if (
        paid != measure(proof)
        or any(
            proof[k] != scalar[k]
            for k in ("meter", "funding", "left_units", "right_units")
        )
        or reference["open"] != scalar["open"]
        or scalar["work"]["reads"] - paid["paid"] != existing["seed"]
        or [r[:4] for r in reference.get("rectangle", [])]
        != [r[:4] for r in proof.get("rectangle", [])]
        or reference["proof"]["ids"] != proof["proof"]["ids"]
        or any(
            reference[name][k] != proof[name][k]
            for name in ("left", "right")
            for k in ("distinct", "classes", "seeded", "signatures")
        )
    ):
        raise ValueError("signature, activation or output mismatch")
    # Both resumable streams offer each bridge and finish each head
    # at identical cumulative costs, even at a zero-price completion.
    upper = min(existing["sliced"]["upper"], paid["paid"])
    lower = max(existing["sliced"]["lower"], paid["lower"])
    if upper < lower:
        raise ValueError("inconsistent lower and upper bounds")
    return dict(name=new["name"], funded=paid, joint_lower=lower, joint_upper=upper)
