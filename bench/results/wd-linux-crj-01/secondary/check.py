"""Verify the aggregate HDT receipt, optionally against three public reference documents."""
import hashlib
import json
from pathlib import Path
import sys

PIN = "9db6bcb69091fb12cec87be434925ea23862e3c0629f884758a49fc4bb141870"


def require(value):
    if not value:
        raise ValueError("receipt mismatch")


def digest(body):
    return hashlib.sha256(body).hexdigest()


def pinned(path, expected):
    require(path.is_file() and not path.is_symlink() and path.stat().st_size < 524288)
    body = path.read_bytes()
    require(digest(body) == expected)
    return json.loads(body)


def check_summary(data):
    require(data["format"] == "posthoc-hdt-typed-v1" and data["scope"] == "secondary_only")
    require(data["primary_changed"] is False and data["included_in_performance"] is False)
    base = data["workload"]
    secondary = data["secondary_reference"]
    require((base["assigned"], base["primary"], base["primary_within_row_cap"]) == (2658, 1249, 1247))
    require(base["assigned"] == base["primary"] + secondary["identities"] + base["without_direct_reference"])
    require(data["shared_primary"] == 1236 and data["shared_secondary"] == secondary["identities"] == 16)
    require(data["conflicts"] == 0 and data["reused_control"] == 1)
    panels = data["panels"]
    require([(p["controls"], p["targets"], p["refused"]) for p in panels] == [(3, 3, 1), (10, 14, 0)])
    for p in panels:
        require(p["targets"] + p["controls"] == p["assigned"] and p["targets"] == p["refused"] + p["added"])
    for metric, field in (("rows", "rows"), ("blank_labels", "blank_labels"), ("identities", "added")):
        require(sum(p[field] for p in panels) == secondary[metric])
    require(len(data["sweeps"]) == 6)
    for position, sweep in enumerate(data["sweeps"], 1):
        require(sweep["position"] == position and sweep["interface"] == ("embedded" if position <= 3 else "HTTP"))
        require(sweep["grades"] == dict(match=1236, unverified=16, incomplete=1406))
        require(sum(sweep["grades"].values()) == base["assigned"])
        require(sum(sweep["incomplete_by_status"].values()) == sweep["grades"]["incomplete"])
        require(sweep["delivered"] == data["shared_primary"] + secondary["identities"] == 1252)
        require(sweep["secondary"] == secondary and sweep["unresolved_completions"] == 0)
    require(data["comparisons"] == sum(s["secondary"]["identities"] for s in data["sweeps"]) == 96)


def check_sources(data, paths):
    pins = data["pins"]
    docs = [pinned(path, pin) for path, pin in zip(
        paths, [pins["supplement_sha256"], *pins["panel_registrations_sha256"]], strict=True)]
    receipt, first, second = docs
    require(first["graph"] == second["graph"] and first["limits"] == second["limits"])
    require(receipt["isolated_v3_sha256"] == pins["primary_sha256"])
    require(receipt["manifest_sha256"] == second["manifest_sha256"] == pins["workload_sha256"])
    require(receipt["blank_node_check"] == second["blank_node_check"] == "isolated-v1")
    answers = {}
    reused = 0
    for i, (key, plan) in enumerate((("pairs", first), ("witness", second))):
        panel = receipt[key]
        require(panel["sealed"]["registration"] == pins["panel_registrations_sha256"][i])
        cases = panel["cases"]
        order = [*plan["controls"], *plan["targets"]]
        require(order == plan["order"] == list(cases) and set(order) == set(plan["query_sha256"]))
        accepted = []
        refused = 0
        for name in order:
            identity = plan["query_sha256"][name]
            item = cases[name]
            if name in plan["controls"]:
                if identity in answers:
                    require(answers[identity] == item)
                    reused += 1
                continue
            if item == "oversized_rows":
                refused += 1
                continue
            count, signature, blanks = item
            require(identity not in answers and len(bytes.fromhex(signature)) == 32)
            require(0 < blanks <= count <= plan["limits"]["max_rows"] == 100000)
            answers[identity] = item
            accepted.append(item)
        require(data["panels"][i] == dict(assigned=len(order), controls=len(plan["controls"]),
                targets=len(plan["targets"]), added=len(accepted), refused=refused,
                rows=sum(t[0] for t in accepted), blank_labels=sum(t[2] for t in accepted)))
    require(reused == data["reused_control"] and len(answers) == data["shared_secondary"])
    entries = [[identity, *answers[identity]] for identity in sorted(answers)]
    body = (json.dumps(entries, separators=(",", ":")) + "\n").encode()
    require(digest(body) == data["secondary_reference"]["ledger_sha256"])


def main(args):
    if len(args) not in (0, 3):
        raise SystemExit("Run check.py [SUPPLEMENT FIRST_REGISTRATION SECOND_REGISTRATION]")
    data = pinned(Path(__file__).with_name("secondary.json"), PIN)
    check_summary(data)
    if args:
        check_sources(data, [Path(v) for v in args])
    print("Verified summary and reference commitment" if args else "Verified summary only")


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except (ValueError, KeyError, IndexError, TypeError, OSError):
        raise SystemExit("Rejected receipt or evidence")
