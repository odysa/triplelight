"""Audit arithmetic, role mappings and witnesses without opening the external graph."""
import csv
from fractions import Fraction
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from derive import DICTIONARY, PANEL, SOURCE, raw
from witnesses import DATA, check_file, classify, need

STUDY = "0ccbd5d6e150cca741e981b2658db6d90c52de95951741c0d516731b333aa001"
WAVE = "37cc04752fc0768521ec8360ad3a6a8a261ac55d1a29041bd5ce00543ec1cde7"
RAW = "3833ff0d82803dac854f949a305a95b830aab65781a2f760eab09e5f7bf032a3"
KINDS = ["uniform_unique", "uniform_mobile", "mixed_unique", "mixed_mobile_exact",
         "mixed_mobile_displaced", "mixed_mobile_different", "all"]
COUNTS = ["blocks", "slots", "positive106", "positive279", "positive_blocks106",
          "positive_blocks279", "mass106", "mass279"]
OUTER = ("106", "279")
TARGETS = ("4", "16", "64", "256", "1024")


def digest_file(path):
    return raw.digest(path)


def read(path):
    return json.loads(path.read_bytes())


def manifest(root):
    before = root / "SHA256SUMS"
    records = []
    for p in sorted(root.rglob("*")):
        need(not p.is_symlink(), "unexpected link")
        if p == before or p.is_dir():
            continue
        need(p.is_file(), "unexpected file")
        records.append(f"{digest_file(p)}  {p.relative_to(root).as_posix()}\n")
    return "".join(records).encode("ascii")


def provenance():
    history = read(SOURCE / "history.json")
    need(history["revision"] == "7760c2b5fdde523816e3da6f5aca95562003b650", "source revision")
    for name, pin in history["files"].items():
        need(digest_file(SOURCE / name) == pin, "changed source " + name)
    pins = raw.PINS
    graph = pins["graph"]
    variant = read(SOURCE / "variant.json")
    projection = read(SOURCE / "projection.json")
    registration = read(SOURCE / "registration.json")
    receipt = read(SOURCE / "receipt.json")
    run = read(DATA / "RECORD.json")
    need(digest_file(SOURCE / "variant.json") == graph["mapping_sha256"], "variant")
    need(digest_file(SOURCE / "projection.json") ==
         pins["source"]["files"]["bench/results/wdbench-hdt-tail/projection.json"], "projection")
    for key in ("dataset", "expected_triples", "hdt_sha256"):
        need(graph[key] == variant[key] == registration["graph"][key], key)
    need(graph["graph_variant"] == registration["graph"]["graph_variant"] == variant["variant"],
         "variant name")
    need(registration["sample"]["complete_tables"] and registration["source"] == "tables",
         "incomplete acquisition")
    for key in ("query_sha256", "case", "properties"):
        need(PANEL[key] == registration["sample"][key], "registration " + key)
    need(PANEL["bytes"] == run["input_bytes"] == receipt["bytes"] == 24 * PANEL["rows"] == 279825720,
         "numeric stream length")
    need(PANEL["rows"] == registration["sample"]["triples"] == receipt["records"], "records")
    need(PANEL["sha256"]["SPO"] == run["input_sha256"] == receipt["sha256"] ==
         read(DATA / "witness.json")["sha256"] == RAW, "raw commitment")
    need(digest_file(DATA / "census.tsv") == run["census"], "census commitment")
    original = HERE / "controls" / "acquisition.sha256"
    need(digest_file(original) == STUDY, "acquisition identity")
    # The sole normalization removes a terminal blank line in the proof.
    proof = (HERE / "study" / "PROOF.md").read_bytes()
    normalized = manifest(HERE / "study")
    need(normalized == (HERE / "study" / "SHA256SUMS").read_bytes(), "study inventory")
    restored = normalized.replace(sha256(proof).hexdigest().encode(), sha256(proof + b"\n").hexdigest().encode())
    need(restored == original.read_bytes(), "unexpected archival change")
    for name, pin in run["files"].items():
        need(digest_file(HERE / "study" / "src" / name) == pin, "native source")
    for p in OUTER:
        table = pins["tables"][p]
        need(projection[f"P{p}.pairs"] == dict(bytes=8 * table["rows"], sha256=table["sha256"]),
             "projected table identity")
        need(receipt["rows"][p] == table["rows"], "table rows")
    need(read(HERE / "controls" / "predicate-ids.json") ==
         dict(ids=DICTIONARY["ids"], scope="predicate payload only"), "dictionary receipt")
    need(read(HERE / "controls" / "raw.json") == dict(order="SPO", bytes=PANEL["bytes"],
         rows=PANEL["rows"], sha256=RAW, reverse_tables=pins["tables"]), "reverse projection receipt")
    need(DICTIONARY["ids"] == {f"http://www.wikidata.org/prop/direct/P{p}": i
                               for p, i in zip(OUTER, (61, 1682), strict=True)}, "predicate ordinals")


def read_table(name, fields):
    records = {}
    with (DATA / name).open(encoding="ascii") as file:
        reader = csv.DictReader(file, delimiter="\t")
        for row in reader:
            key = tuple(row.pop(f) for f in fields)
            need(key not in records and None not in row, "duplicate row or excess field")
            records[key] = {k: Fraction(v) for k, v in row.items()}
    return records


def audit_tables():
    index = ["outer", "target", "profile"]
    groups = set(product(OUTER, TARGETS, (*OUTER, "both")))
    full = read_table("census.tsv", [*index, "kind"])
    rates = read_table("summary.tsv", index)
    need(set(rates) == groups and set(full) == {(*key, k) for key in groups for k in KINDS},
         "incomplete panel")
    prices = {}
    for key in sorted(groups):
        p, target, profile = key
        rows = [full[(*key, name)] for name in KINDS]
        all_values = rows[-1]
        for column, total in all_values.items():
            parts = [s[column] for s in rows[:-1]]
            need(all(v >= 0 and v.denominator == 1 for v in parts), "invalid integer")
            need(total == (max(parts) if column == "max_slots" else sum(parts)), "class partition")
        # Remove the two rejection classes from the total to avoid
        # duplicating the historical report's addition of four classes.
        rate = rates[key]
        for col in COUNTS:
            n = all_values[col]
            exact = n - rows[4][col] - rows[5][col]
            need(rate[col] == n and rate["exact_" + col] == exact, "coverage count")
            error = abs(100 * exact / n - rate["pct_" + col])
            need(error <= Fraction(1, 2_000_000), "coverage percentage")
        need(rate["unique_slots"] == rows[0]["slots"] + rows[2]["slots"], "forced coverage")
        need(rate["uniform_slots"] == rows[0]["slots"] + rows[1]["slots"], "uniform coverage")
        need(rate["mixed_unique_slots"] == rows[2]["slots"], "mixed unique coverage")
        for col in ("blocks", "slots", "mass106", "mass279"):
            need(rate["extra_" + col] == rows[3][col] and rate["displaced_" + col] == rows[4][col],
                 "classification detail")
        directory = 12 * ((int(rate["blocks"]) - 1) // 32)
        need(rate["directory_bytes"] == directory and rate["margin_bits"] == all_values["marginal_bits"],
             "margin stream")
        for price, field in [("margins_B", ""), ("ids_B", "id_bits"), ("weights_B", "weight_bits")]:
            tail = 0
            if field:
                tail = all_values[field]
                need(rate[field] == tail, "exception bits")
            payload = int(rate["margin_bits"] + tail)
            need(rate[price] == 64 + directory + (payload + 7) // 8, "stream bytes")
        if profile == "both":
            prices[p, target] = int(rate["ids_B"])
            for col in COUNTS:
                a, b = [rates[p, target, q]["exact_" + col] for q in OUTER]
                need(a + b - rate[col] <= rate["exact_" + col] <= min(a, b), "joint coverage")
    readme = (HERE / "README.md").read_text(encoding="utf-8")
    for outer, inner in product(OUTER, repeat=2):
        r = rates[outer, "64", inner]
        fields = ("blocks", "slots", "positive" + inner, "mass" + inner)
        expected = " | ".join(f'{float(r["pct_" + name]):.3f}%' for name in fields)
        need(f"| P{outer} → P{inner} | {expected} |" in readme, "stale coverage table")
    examples = read(DATA / "witness.json")["ordered_joint"].values()
    need(sum(x["subset"]["tested"] for x in examples) == 31732, "candidate denominator")
    displaced = [full[p, "4", "both", "mixed_mobile_displaced"] for p in OUTER]
    need(sum(s["blocks"] for s in displaced) == 58 and sum(s["slots"] for s in displaced) == 233
         and max(s["max_slots"] for s in displaced) == 5, "unreported displacement cases")
    need(digest_file(SOURCE / "wave-report.json") == WAVE, "comparison receipt")
    baseline = read(SOURCE / "wave-report.json")["shape"]["huffman"]
    axes = baseline["numeric_image"][2] - baseline["navigation"][2]
    best = sum(min(prices[p, t] for t in TARGETS) for p in OUTER)
    need(axes == 13_979_016 and best == 13_153_320, "common axes or model minima")
    need(baseline["navigation"][2] == 12_145_348, "wavelet denominator")
    headroom = baseline["by_predicate"]["279"]["wave_wire"] - prices["279", "64"]
    need(headroom == 707_231, "reverse navigation budget")
    return dict(census=len(full), summary=len(rates), lossless_model=best, common_axes=axes,
                baseline_navigation=baseline["navigation"][2], p279_reverse_budget=headroom)


def examples():
    colors = ((4, 0), (942, 2), (4, 0))
    need(classify((0, 1, 1, 2), colors) == "mixed_mobile_displaced", "displacement control")
    need(classify((0, 2, 0, 1), colors) == "mixed_mobile_different", "unequal totals control")
    need(classify((0, 2, 0, 1), (colors[1], colors[0], colors[2])) == "mixed_mobile_exact",
         "exact mobile control")
    need(classify((0, 2, 0, 1), (colors[0],) * 3) == "uniform_mobile", "uniform control")


if __name__ == "__main__":
    need(manifest(HERE) == (HERE / "SHA256SUMS").read_bytes(), "package drift")
    provenance()
    examples()
    check_file(HERE / "displacements.tsv")
    print(json.dumps(audit_tables(), sort_keys=True))
