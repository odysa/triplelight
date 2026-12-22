"""Translate ordered leader frequencies to the byte and residual payment counters."""

from collections import Counter
import json

from . import role_payment as data, role_residue_profile as residual
from .role_costs import require

PHASES = ("empty", "exterior", "boundary", "gap", "interior", "filtered_miss")


def prices():
    previous = data.prior.previous.payload()
    refined = data.prior.payload()
    charges = data.payload()
    traffic = json.loads(data.prior.masks.calls.threshold.PACKET.read_bytes())
    for family in ("panels", "extras"):
        for label, rows in previous[family].items():
            ref = traffic[family][label]
            forecast = data.prior.masks.calls.threshold.decode(ref)
            lines = refined[family][label]
            fees = charges[family][label]
            for old, record, cost, first in zip(rows, lines, fees, ref, strict=True):
                mode, policy, star, *_ = first.split()
                meter = residual.meter(old, record)
                pay = data.charge(meter, cost)
                history = forecast[mode, policy, int(star)]
                require(
                    pay["boundary"] == history["finger_boundary"]
                    and pay["empty"] == history["finger_empty"]
                    and pay["interior"] <= history["finger_interior"],
                    "inconsistent credited class",
                )
                for view in ("Marks", "Stream") if mode == "Marks" else (mode,):
                    yield family, label, (view, policy, int(star)), meter, pay


def profile():
    result = {}
    for family, _, (_, policy, _), work, pay in prices():
        bill = pay.copy()
        delta = 8 * (work["original"] - work["tests"])
        loads = 4 * pay["uses_low"]
        bill.update(n=1, removed=delta, extra=loads)
        field = "wins" if delta > loads else "losses" if delta < loads else "ties"
        bill[field] = 1
        for name in (family, family + "/" + policy):
            result.setdefault(name, Counter()).update(bill)
    return dict(inputs=data.RAW, groups=result)


if __name__ == "__main__":
    print(json.dumps(profile(), indent=2, sort_keys=True))
