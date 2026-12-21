#!/usr/bin/env python3
"""Render the WD2 transfer, observed alternatives and offline price studies from verified receipts."""
import argparse
from fractions import Fraction
from pathlib import Path
import sys

from corpus_extended import read_run
from corpus_pack import digest, encoded, parse, require
from corpus_trial_tables import table

TAGS = [f"costs-crj467-price1-{m}" for m in ("ids", "http")]


def decimal(value):
    if value is None:
        return "—"
    number = Fraction(*value) if isinstance(value, (tuple, list)) else Fraction(value)
    return f"{float(number):.6f}" if number.denominator > 1 else str(number)


def joined(names):
    return ", ".join(names) or "—"


def transfer(records):
    for name, cohort in records.items():
        n = len(cohort["counts"])
        size = f"{n}/{n + len(cohort['excluded'])}"
        if not n:
            yield (name, size, cohort["unavailable"], *["—"]*7)
        for arm, a in cohort.get("performance", {}).items():
            losses = [a["at_price"][str(p)]["excess"] for p in (1, 4, 16)]
            values = (*a["expected"], a["pooled_ratio"], a["any_mix_ratio"], *losses)
            yield (name, size, arm, *map(decimal, values))


def empirical(panel):
    for family, data in panel.items():
        for scope, target in (("pooled", "pooled_ratio"), ("any_mix", "any_mix_ratio")):
            trial = data[scope]
            missed = joined(data["excluded"])
            if "selected" not in trial:
                yield family, scope, missed, trial["unavailable"], "—", "—", "—", "—"
                continue
            fit = trial["selected"]
            values = [trial.get("held_out", {}).get(kind, {}).get(target) for kind in ("pure", "mixed")]
            yield (family, scope, missed, joined(fit["pure_ties"]), decimal(fit["pure"]["ratio"]),
                   decimal(fit["mixed"]["ratio"]), *map(decimal, values))


def anchors(record):
    fields = ("events", "1", "4", "16", "items")
    for name, row in record["ratios"].items():
        yield (name, row["counts"]["events"], row["counts"]["items"],
               *(decimal(row["aggregate"][k]) for k in fields))


def ranges(record):
    for limits, study in record["ranges"].items():
        for scope, fit in study["fitted"].items():
            fold = (study["held_out"] or {}).get(scope, {})
            score = fit["scores"][fit["pure"]]
            tie_range = fold.get("pure", {}).get("attainable_extrema", [])
            held = [fold.get(t, {}).get("ratio") for t in ("pure", "mixed")]
            yield ("[1,16]" if limits == "unit_to_sixteen" else "[0,∞)", scope,
                   joined(fit["pure_ties"]), decimal(score), decimal(fit["mixed"]["ratio"]),
                   *map(decimal, held), "–".join(map(decimal, tie_range)) or "—")


def sources(folder):
    hashes, records = {}, {}
    for name in ("training", "transfer", "risk", "offline"):
        raw = (folder / (name + ".json")).read_bytes()
        records[name], hashes[name] = parse(raw), digest(raw)
        require(encoded(records[name]) == raw, "noncanonical price source")
    locked, risk, offline = (records[k] for k in ("transfer", "risk", "offline"))
    require(locked["training_sha256"] == hashes["training"], "different training decision")
    packs = risk["packs_sha256"]
    require(packs == locked["wd2_sha256"] == offline["packs_sha256"] and list(packs) == TAGS
            and risk["plan_sha256"] == offline["plan_sha256"], "inconsistent campaign sources")
    require(all(read_run(folder / (k + ".json.gz"), k)[1] == packs[k] for k in TAGS), "changed pack")
    require(set(offline["panels"].values()) == offline["reports"].keys()
            and all(digest(encoded(v)) == k for k, v in offline["reports"].items()), "offline panel digest")
    return hashes, locked, risk, offline


def render(folder):
    hashes, locked, risk, offline = sources(folder)
    lines = ["# WD2 price comparisons", "", "## Verified inputs", ""]
    lines += table(["Receipt", "SHA-256"], ((f"[{name}]({name}.json)", h) for name, h in hashes.items()))
    lines += ["## Synthetic choice transferred to the evaluation cohorts", "",
              "The comparator chooses among ten measured alternatives per ID and price. E counts deliveries "
              "and U distinct purchases. Ratios take the worst price on the pooled cohort or the worst "
              "ID. Excess at each price is additional work above per-ID selection. The first row for "
              "each cohort uses the frozen choice. The second shows the other pure training tie.", ""]
    lines += table(["Cohort", "Eligible", "Arm", "E", "U", "Pooled", "Worst ID", "Excess 1", "Excess 4",
                    "Excess 16"], transfer(locked["cohorts"]))
    lines += ["## Fitting to the observed alternatives", "",
              "Paired and meeting each include six policies. Joint uses all twelve. "
              "Pooled gives every included ID one occurrence. The any_mix objective allows arbitrary ID "
              "frequencies. Pure ties are listed in selection order. Held columns score each query with "
              "its own leave-one-query-out choice. A dash marks a missing quantity or an empty list.", ""]
    for tag in TAGS:
        lines += [f"### {tag}", ""]
        lines += table(["Family", "Objective", "Omitted", "Pure optima", "Pure", "Mixed", "Held pure",
                        "Held mixed"], empirical(risk["campaigns"][tag]))
    lines += ["## Exact offline prefix comparisons", "",
              "Only ordinary direct schedules enter the game. Each row uses the complete five-arm "
              "intersection on that model. The first table reports summed counts and their ratio to "
              "the corresponding summed cuts. The second gives worst-price fits and held-out scores. "
              "Independent prices can vary per ID. Arbitrary also varies ID frequencies. The last column "
              "gives the attainable held-out extrema over pure training ties under arbitrary frequencies.", ""]
    for checksum, panel in offline["reports"].items():
        tags = joined(k for k in TAGS if offline["panels"][k] == checksum)
        for model, record in panel.items():
            lines += [f"### {model} ({tags})", "", f"Excluded IDs — {joined(record['excluded'])}", ""]
            if "unavailable" in record:
                lines += [record["unavailable"], ""]
                continue
            lines += table(["Arm", "E", "U", "E/OPT", "p=1", "p=4", "p=16", "U/OPT"], anchors(record))
            lines += table(["Prices", "Scope", "Pure optima", "Pure", "Mixed", "Held pure", "Held mixed",
                            "Held tie range"], ranges(record))
    return "\n".join(lines).encode()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--verify", type=Path)
    args = parser.parse_args()
    raw = render(args.folder)
    if args.verify:
        require(args.verify.read_bytes() == raw, "price table drift")
    else:
        sys.stdout.buffer.write(raw)
