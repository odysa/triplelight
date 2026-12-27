"""Reconstruct the published tables from aggregate evidence alone. Python 3.10+."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
PIN = "8395715760c53cdc4e78b67f8babc1e7e3b6c3970b0df2b08efc12ed82e9fafe"
INTERFACES = ("embedded", "http")
POLICIES = ("baseline", "meeting")
READERS = ("independent", *INTERFACES)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def fields(d, *keys):
    require(type(d) is dict and d.keys() == set(keys), "unexpected fields")


def fixed(d, **values):
    for k, v in values.items():
        require(k in d and type(d[k]) is type(v) and d[k] == v, "protocol changed")


def numbers(d):
    require(all(type(n) is int and n >= 0 for n in d.values()), "nonnegative integers required")


def commitment(value):
    require(type(value) is str and len(value) == 64 and all(c in "0123456789abcdef" for c in value),
            "invalid aggregate commitment")


def coupled(data):
    fields(data, "archive_sha256", "readers", "checks", "policy", "row_cap",
           "byte_cap", "deadline_seconds", "grace_seconds")
    fixed(data, policy="baseline", row_cap=100000, byte_cap=32 << 20, deadline_seconds=60, grace_seconds=2)
    commitment(data["archive_sha256"])
    readers = data["readers"]
    fields(readers, *READERS)
    fields(data["checks"], *INTERFACES)
    source = readers["independent"]
    for name, reader in readers.items():
        fields(reader, "bags_sha256", "complete", "controls_passed", "rows",
               "affected_rows", "coupled_rows", "labels")
        commitment(reader["bags_sha256"])
        numbers({k: v for k, v in reader.items() if k != "bags_sha256"})
        fixed(reader, complete=3, controls_passed=3)
        require(3 <= reader["coupled_rows"] <= reader["affected_rows"] <= reader["rows"] <= 300000,
                "inconsistent row counts")
        require(6 <= reader["labels"] <= 6 * reader["affected_rows"], "inconsistent blank counts")
        require(reader == source, "aggregate answer disagreement")
    matches = 0
    for checks in data["checks"].values():
        fields(checks, "independent_rechecks", "recorded_bijections", "recorded_canonical_matches")
        numbers(checks)
        require(set(checks.values()) == {source["complete"]}, "incomplete comparison")
        matches += checks["independent_rechecks"]
    return source, matches


def enlarged(data):
    fields(data, "archive_sha256", "expected_group_sha256", "observed_group_sha256", "counts",
           "joint_histogram", "row_cap", "byte_cap", "deadline_seconds", "grace_seconds", "merge_scratch_mib")
    fixed(data, row_cap=1250000, byte_cap=512 << 20, deadline_seconds=180, grace_seconds=0, merge_scratch_mib=128)
    commitment(data["archive_sha256"])
    commitment(data["expected_group_sha256"])
    require(data["expected_group_sha256"] == data["observed_group_sha256"], "verified subset disagrees")
    cells, patterns = Counter(), set()
    cohort = 0
    groups = data["joint_histogram"]
    require(type(groups) is list, "histogram")
    for group in groups:
        fields(group, "cases", "outcomes")
        n, outcomes = group["cases"], group["outcomes"]
        require(type(n) is int and 0 < n <= 2, "case weight")
        fields(outcomes, *POLICIES)
        pattern = []
        for policy in POLICIES:
            fields(outcomes[policy], *INTERFACES)
            for mode in INTERFACES:
                status = outcomes[policy][mode]
                require(status in ("verified", "deadline"), "unexpected result")
                cells[policy, mode, status] += n
                pattern.append(status)
        require(tuple(pattern) not in patterns, "split histogram bucket")
        patterns.add(tuple(pattern))
        cohort += n
    require(cohort == 2 and sum(cells.values()) == 8, "incomplete schedule")
    c = data["counts"]
    fields(c, "verified", "deadline", "cleaned", "observed_cold", "deadline_with_http_success_header",
           "deadline_without_final_worker_ledger", "rows_across_verified_responses",
           "bytes_across_verified_responses", "verified_with_one_blank")
    numbers(c)
    for status in ("verified", "deadline"):
        require(sum(v for key, v in cells.items() if key[-1] == status) == c[status], "status count")
    require(c["cleaned"] == c["observed_cold"] == 8, "incomplete environment checks")
    require(c["deadline_with_http_success_header"] <= sum(cells[p, "http", "deadline"] for p in POLICIES),
            "response header count")
    require(c["deadline_without_final_worker_ledger"] == c["deadline"], "missing final ledgers")
    require(c["verified_with_one_blank"] <= c["verified"], "blank count")
    for total, normal, maximum in (("rows_across_verified_responses", 100000, data["row_cap"]),
                                    ("bytes_across_verified_responses", 32 << 20, data["byte_cap"])):
        require(normal * c["verified"] < c[total] <= maximum * c["verified"], "volume")
    return cells


def render(evidence):
    fields(evidence, "format", "common", "historical_credit", "coupled", "enlarged")
    fixed(evidence, format="wd-recovery-01", historical_credit=False)
    common = dict(worker_mib=12288, cache_mib=6144, query_mib=1024, client_mib=1024,
                  swap_mib=0, startup_seconds=300)
    fields(evidence["common"], *common)
    fixed(evidence["common"], **common)
    source, matches = coupled(evidence["coupled"])
    matrix = enlarged(evidence["enlarged"])
    totals = evidence["enlarged"]["counts"]
    lines = [
        "### Blank labels shared across rows",
        "",
        f"All {matches} comparisons passed. The {source['complete']} reference answers contain "
        f"{source['rows']:,} rows, including {source['affected_rows']} with blank nodes. "
        f"{source['coupled_rows']} rows link multiple distinct blanks. "
        f"The sum of within-answer label counts is {source['labels']}.",
        "",
        "| Interface | Complete | Whole-answer bijections | Independent rechecks |",
        "|---|---:|---:|---:|",
    ]
    for name, title in zip(INTERFACES, ("Embedded Rust", "HTTP")):
        checked = evidence["coupled"]["checks"][name]
        n = evidence["coupled"]["readers"][name]["complete"]
        lines.append(f"| {title} | {n} | {checked['recorded_bijections']} | {checked['independent_rechecks']} |")
    lines += [
        "",
        "### Enlarged response budgets",
        "",
        "| Requested policy | Embedded verified | Embedded deadline | HTTP verified | HTTP deadline |",
        "|---|---:|---:|---:|---:|",
    ]
    for policy in POLICIES:
        counts = [str(matrix[policy, mode, status]) for mode in INTERFACES for status in ("verified", "deadline")]
        lines.append("| " + policy.capitalize() + " | " + " | ".join(counts) + " |")
    lines += [
        "",
        f"{totals['verified']} of {sum(matrix.values())} attempts verified. "
        f"The verified responses total {totals['rows_across_verified_responses']:,} rows and "
        f"{totals['bytes_across_verified_responses']:,} payload bytes, counting repeated answers across arms.",
    ]
    return "\n".join(lines)


def load():
    raw = (HERE / "evidence.json").read_bytes()
    require(sha256(raw).hexdigest() == PIN, "evidence commitment changed")
    return json.loads(raw)


def main():
    block = render(load())
    text = (HERE / "README.md").read_text(encoding="utf-8")
    require(text.count("<!-- results -->\n" + block + "\n<!-- end results -->") == 1, "table changed")
    print(block)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, TypeError, KeyError):
        print("Aggregate evidence or tables failed verification.", file=sys.stderr)
        sys.exit(1)
