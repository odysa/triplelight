"""Read-only consistency check of the published path admission receipt."""
from collections import Counter
from hashlib import sha256
from itertools import product
import json
from pathlib import Path

RECEIPT = "808a928ee7b8e19a540704bce6eeba697536728b18e9fdf1529af14382049643"
MODES = ("ids", "http")
ARMS = ("main", "unset", "chain", "group", "power", "all")
CASES = ("paths/216", "c2rpqs/222", "paths/213", "multiple_bgps/677",
         "paths/10", "c2rpqs/117")
TARGET = {"paths/216": "chain", "paths/213": "group", "c2rpqs/222": "power"}
COUNTERS = {
    "chain": set(),
    "group": {"groups", "prefixes", "tests"},
    "power": {"closure_keys", "power_centers", "power_states", "power_steps",
              "power_witnesses", "spoke_steps"},
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unique(items):
    obj = dict(items)
    require(len(obj) == len(items), "duplicate field")
    return obj


def same(actual, expected, message):
    # JSON encoding also distinguishes an integer from a boolean.
    require(json.dumps(actual, sort_keys=True, allow_nan=False) ==
            json.dumps(expected, sort_keys=True, allow_nan=False), message)


def review(data):
    require(set(data) == {"format", "stages", "revisions", "totals", "targets",
                          "sessions"} and data["format"] == "path-admission-v1",
            "receipt schema")
    counts = Counter()
    matrix = {op: {mode: dict(required=0, admitted=0, declined=0)
                   for mode in MODES} for op in TARGET.values()}
    profiles = {}
    flagged = []
    schedule = product(MODES, ARMS)
    for slot, ((mode, arm), session) in enumerate(
            zip(schedule, data["sessions"], strict=True), 1):
        counts["sessions"] += 1
        require(set(session) == {"slot", "interface", "arm", "mark", "calls"},
                "session fields")
        same([session["slot"], session["interface"], session["arm"]],
             [slot, mode, arm], "session order")
        passed = True
        for case, call in zip(CASES, session["calls"], strict=True):
            require(set(call) == {"case", "status", "v3", "prior", "plans", "event"},
                    "call fields")
            same([call["case"], call["status"], call["v3"], call["prior"]],
                 [case, "ok", "match", "agree"], "case order or attested result")
            counts["assigned"] += 1
            counts["issued"] += int(call["status"] != "unissued")
            counts["ok"] += int(call["status"] == "ok")
            counts["matched"] += int(call["v3"] == "match")
            counts["prior_agreement"] += int(call["prior"] == "agree")
            op = TARGET.get(case)
            expected = op is not None and arm in (op, "all")
            event = call["event"]
            require(type(call["plans"]) is int and call["plans"] > 0, "plan count")
            if not expected:
                counts["off_target"] += 1
                counts["off_target_events"] += int(event is not None)
                require(event is None, "unexpected reduction")
                continue
            require(isinstance(event, dict) and set(event) ==
                    {"operator", "decision", "work"} and event["operator"] == op,
                    "missing or misdirected reduction")
            work = event["work"]
            require(set(work) == COUNTERS[op] and all(
                type(v) is int and v >= 0 for v in work.values()), "work profile")
            same(work, profiles.setdefault(op, work), "inconsistent counter profile")
            decision = event["decision"]
            require(decision in ("admit", "decline"), "event decision")
            outcome = "admitted" if decision == "admit" else "declined"
            for key in ("required", outcome):
                matrix[op][mode][key] += 1
                counts[key] += 1
            passed &= decision == "admit"
        counts["healthy"] += int(passed)
        if not passed:
            flagged.append(slot)
        require(session["mark"] == ("complete" if passed else "flagged"),
                "session disposition")
    same(data["totals"], dict(counts), "aggregate counts")
    same(data["targets"], matrix, "operator and interface counts")
    require(flagged == [4, 6, 10, 12] and counts["admitted"] < counts["required"],
            "expected a failed admission")
    same(data["stages"], dict(phase="diagnostic", capture="closed", receiver="flagged",
                               review="withheld", ticket=False, comparison="blocked"),
         "stage disposition")
    return counts, matrix, flagged, profiles


def main():
    raw = Path(__file__).with_name("receipt.json").read_bytes()
    counts, matrix, flagged, profiles = review(json.loads(raw, object_pairs_hook=unique))
    require(sha256(raw).hexdigest() == RECEIPT, "published receipt changed")
    print(f"Verified the negative receipt. Gate withheld. Flagged sessions {flagged}.")
    print(f"{counts['matched']}/{counts['assigned']} reported V3 matches, "
          f"{counts['admitted']}/{counts['required']} required interventions admitted.")
    for case, op in TARGET.items():
        by_mode = matrix[op]
        split = ", ".join(f"{m} {by_mode[m]['admitted']}/{by_mode[m]['required']}"
                          for m in MODES)
        print(case, op, split)
    group = profiles["group"]
    floor = group["prefixes"] + group["tests"]
    print(f"Group request lower bound {floor:,} per attempt. "
          f"Gap to the allowance {(1 << 23) - floor:,}. Groups {group['groups']:,}.")


if __name__ == "__main__":
    main()
