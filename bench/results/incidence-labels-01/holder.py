"""Replay answers and split-file counters on a holder's two small historical ledgers."""

import json

from account import ARMS, DETAIL, HINTS, LANES, PAIR, check_meter, compact, need, tsv


def meter(record, hint):
    size = 22395734 if hint else 4814939928
    agencies = HINTS if hint else ["directory", "headers", *LANES]
    parts = record["by_region"]
    need(
        set(parts) <= set(agencies)
        and all(v > 0 for v in parts.values())
        and sum(parts.values()) == record["bytes"],
        "holder meter regions",
    )
    counts = []
    for unit in (4096, 16384):
        obj = record[str(unit)]
        total = unit * obj["distinct"]
        clip = total - (-size % unit)
        need(
            obj["padded_bytes"] == total
            and obj["file_bytes"] in ((clip, total) if hint else (clip,)),
            "holder page clipping",
        )
        counts.append(obj["distinct"])
    cost = record["bytes"], *counts, record["pread_calls"]
    check_meter(cost)
    return cost


def project(base, trial, frames):
    old = iter(base.splitlines())
    new = iter(trial.splitlines())
    pairs = [PAIR]
    extra = [DETAIL]
    for row, _, requests in frames:
        source = json.loads(next(old))
        need(
            source["i"] == row["i"] and len(source["records"]) == len(requests),
            "base roster",
        )
        for (i, j, op, costs), before in zip(requests, source["records"], strict=True):
            raw = next(new)
            x = json.loads(raw)
            need(
                raw == compact(x).encode()
                and set(x) == {"i", "j", "op", "args", "partner", "coarse", *ARMS}
                and (x["i"], x["j"], x["op"], x["args"], x["partner"])
                == (i, j, op, before["args"], source["partner"])
                and before["op"] == op,
                "argument drift",
            )
            expected = compact(before["oracle"]["value"])
            need(
                compact(x["coarse"]) == compact(before["coarse"])
                and all(
                    compact(before[k]["value"]) == expected for k in ("coarse", "seg")
                ),
                "control drift",
            )
            for arm in ARMS:
                a = x[arm]
                need(
                    set(a) in ({"cost", "value"}, {"cost", "value", "advice"})
                    and compact(a["value"]) == expected,
                    "answer difference",
                )
                if row["mode"] == "I":
                    need(compact(a) == compact(x["coarse"]), "inverse control")
                cost = meter(a["cost"], False)
                parts = a["cost"]["by_region"]
                need(
                    all(
                        parts[k] == costs["coarse"][k] for k in ("directory", "headers")
                    ),
                    "header drift",
                )
                paid = meter(a["advice"], True) if "advice" in a else (0, 0, 0, 0)
                side = a["advice"]["by_region"] if "advice" in a else {}
                both = tuple(a + b for a, b in zip(cost, paid, strict=True))
                check_meter(both)
                pairs.append([i, j, row["mode"], op, arm, *both, *paid[:2]])
                extra.append(
                    [
                        len(extra) - 1,
                        *[parts.get(k, 0) for k in LANES],
                        *[side.get(k, 0) for k in HINTS],
                        paid[3],
                        paid[2],
                    ]
                )
    need(next(old, None) is None and next(new, None) is None, "extra holder record")
    return tsv(pairs), tsv(extra)
