"""Replay four ordered projection campaigns independently. Standard Python 3.11+."""

import argparse
import csv
import io
import gzip
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import audit  # noqa: E402
import scores  # noqa: E402
from scores import check  # noqa: E402

ROOT_FILES = (
    "README.md",
    "audit.py",
    "scores.py",
    "test_replay.py",
    "replay.py",
    "campaigns.json",
    "comparisons.tsv",
)
CAMPAIGNS = ("count-a", "count-b", "visible-a", "visible-b")
ARCHIVE_TABLES = ("latency.tsv", "ratios.tsv", "keys.tsv.gz", "interaction.tsv", "losses.tsv.gz")
ARCHIVE_FIELDS = (
    "primary",
    "all_contrast_losses",
    "body_bytes",
    "diagnostic_responses",
    "responses",
    "rows",
    "workers",
)
INPUTS = ("proof.json", "references.json.gz", "workers.jsonl.gz", "calls.jsonl.gz")
OUTPUTS = (
    "summary.json",
    "latency.tsv",
    "ratios.tsv",
    "interaction.tsv",
    "keys.tsv.gz",
    "losses.tsv.gz",
    "coverage.tsv",
    "decisions.tsv",
    "composition.tsv",
    "blocks.tsv.gz",
)


def seal(folder, names):
    result = []
    for name in sorted(names):
        path = folder / name
        check(path.is_file() and not path.is_symlink(), f"missing or linked {name}")
        result.append(f"{audit.sha(path.read_bytes())}  {name}\n")
    return "".join(result).encode("ascii")


def verify_files(folder, names, expected=None):
    sums = folder / "SHA256SUMS"
    check(sums.is_file() and not sums.is_symlink() and not folder.is_symlink(), "missing manifest")
    check(sums.read_bytes() == seal(folder, names), "file checksum mismatch")
    if expected is not None:
        check(audit.sha(sums.read_bytes()) == expected, "external manifest checksum mismatch")


def load(packet, expected=None):
    names = INPUTS + OUTPUTS
    check(
        {p.name for p in packet.iterdir()} == {*names, "SHA256SUMS"}, "unexpected packet inventory"
    )
    verify_files(packet, names, expected)
    raw = {}
    for name in names:
        compressed = name.endswith(".gz")
        path = packet / name
        with gzip.open(path, "rb") if compressed else path.open("rb") as f:
            data = f.read(4 << 20)
        check(len(data) < 4 << 20, "oversized packet member")
        raw[name] = data
    return raw


def decode(data):
    parsed = json.loads(data)
    check(audit.line(parsed) == data, "noncanonical JSON")
    return parsed


def inputs(raw):
    proof, references, workers, calls = (raw[name] for name in INPUTS)
    return (
        decode(proof),
        decode(references),
        [decode(row) for row in workers.splitlines(keepends=True)],
        [decode(row) for row in calls.splitlines(keepends=True)],
    )


def coverage(diagnostic, timed):
    for phase, samples in (("diagnostic", diagnostic), ("timed", timed)):
        cells = {}
        for r in samples:
            point = tuple(r[k] for k in ("scale", "api", "sweep", "arm"))
            cells.setdefault(point, []).append(r)
        check(len(cells) == 32, "coverage cells")
        for (scale, api, sweep, arm), rows in cells.items():
            planned = 27 if phase == "diagnostic" else 216
            check(len(rows) == planned, "coverage counts")
            # Only emitted after every raw success, exit, body, and transport check has passed.
            yield dict(
                phase=phase,
                scale=scale,
                api=api,
                sweep=sweep,
                arm=arm,
                planned=planned,
                completed=len(rows),
                failed=planned - len(rows),
                timeouts=0,
                fallbacks=(
                    sum("BRIDGE190 fallback" in r["markers"] for r in rows)
                    if phase == "diagnostic"
                    else "untraced"
                ),
                rows=sum(r["rows"] for r in rows),
                body_bytes=sum(r["body_bytes"] for r in rows),
            )


def accounting(timed, tables):
    """Disjoint ledgers for all six contrasts and exact integer inputs for each paired ratio."""
    clock = {}
    for r in timed:
        labels = ("cargo",) if r["profile"] == "cargo" else ("synthetic", r["category"])
        for label in labels:
            point = (r["scale"], r["api"], r["sweep"], label, r["block"], r["arm"])
            clock.setdefault(point, {})[r["key"]] = r["ns"]
    blocks, ledger = [], []
    for row in tables["ratios"]:
        prefix = {k: row[k] for k in ("scale", "api", "sweep", "subset")}
        x, y = row["pair"]
        results = []
        for block in scores.BLOCKS:
            a, b = (clock[(*prefix.values(), block, arm)] for arm in (x, y))
            results.extend(a[k] - b[k] for k in a)
            blocks.append(
                dict(
                    **prefix,
                    pair=row["pair"],
                    block=block,
                    n=len(a),
                    candidate_ns=sum(a.values()),
                    control_ns=sum(b.values()),
                    candidate_p99_ns=max(a.values()),
                    control_p99_ns=max(b.values()),
                )
            )
        if row["subset"] in ("synthetic", "cargo"):
            ledger.append(
                dict(
                    **prefix,
                    pair=row["pair"],
                    n=len(results),
                    faster=sum(d < 0 for d in results),
                    tied=results.count(0),
                    slower=sum(d > 0 for d in results),
                )
            )
    check(len(blocks) == 2304 and len(ledger) == 96, "paired table dimensions")
    check(sum(r["n"] for r in ledger) == 10368, "comparison coverage")
    check(sum(r["slower"] for r in ledger) == len(tables["losses"]), "lost regressions")
    return blocks, ledger


def composition(tables):
    """Reconcile overlapping subsets, then express blocked costs as shares of total time."""
    cells = {}
    for r in tables["latency"]:
        key = r["scale"], r["api"], r["sweep"], r["arm"]
        cells.setdefault(key, {})[r["subset"]] = r
    parts = ("equal", "mixed", "blocked", "resolved")
    check(len(cells) == 32, "composition cells")
    for (scale, api, sweep, arm), totals in cells.items():
        for field in ("n", "total_ns"):
            check(sum(totals[k][field] for k in parts) == totals["synthetic"][field], "subset sum")
        yield dict(
            scale=scale,
            api=api,
            sweep=sweep,
            arm=arm,
            **{k + "_ns": v["total_ns"] for k, v in totals.items()},
            blocked_pct=round(
                100 * totals["blocked"]["total_ns"] / totals["synthetic"]["total_ns"], 2
            ),
        )


def derive(checked, study="count"):
    diagnostic, timed, workers = checked
    tables, summary = scores.reduce(timed, workers, study)
    tables["composition"] = list(composition(tables))
    tables["coverage"] = list(coverage(diagnostic, timed))
    tables["blocks"], tables["decisions"] = accounting(timed, tables)
    summary.update(
        diagnostic_responses=len(diagnostic),
        diagnostic_workers=16,
        incomplete=7776 - len(diagnostic) - len(timed),
        failures=0,
        timeouts=0,
        diagnostic_fallbacks={
            arm: sum("BRIDGE190 fallback" in r["markers"] for r in diagnostic if r["arm"] == arm)
            for arm in scores.DESIGNS[study].arms
        },
        all_contrast_wins=sum(r["faster"] for r in tables["decisions"]),
        all_contrast_ties=sum(r["tied"] for r in tables["decisions"]),
    )
    expected = {scores.DESIGNS[study].arms[0]: 0, "F": 0, "M": 112, "U": 72}
    check(summary["diagnostic_fallbacks"] == expected, "fallback counts")
    raw = {"summary.json": audit.line(summary)}
    for name in OUTPUTS[1:]:
        raw[name] = scores.tsv(tables[name.split(".")[0]])
    return raw


def check_tables(raw, results):
    for name in OUTPUTS:
        check(raw[name] == results[name], f"{name} differs from recomputed table")


def expand(folder, raw, checked):
    folder.mkdir()
    for name, data in raw.items():
        (folder / name.removesuffix(".gz")).write_bytes(data)
    (folder / "diagnostic.tsv").write_bytes(scores.tsv(checked[0]))
    (folder / "timed.tsv").write_bytes(scores.tsv(checked[1]))


def check_archive(entry, results):
    """Cross-check authoring-time tables and summary with campaign-local receipts."""
    summary = decode(results["summary.json"])
    audit.same(entry["summary"], {k: summary[k] for k in ARCHIVE_FIELDS}, "archived summary")
    digests = {n.removesuffix(".gz"): audit.sha(results[n]) for n in ARCHIVE_TABLES}
    audit.same(entry["tables_sha256"], digests, "archived tables")


def comparisons(campaign, results):
    design = scores.DESIGNS[campaign.split("-")[0]]
    source = csv.DictReader(io.StringIO(results["ratios.tsv"].decode("ascii")), delimiter="\t")
    rows = scores.index(list(source), ("scale", "api", "sweep", "subset", "pair"))
    for scale in scores.SCALES:
        for api in scores.APIS:
            for sweep in ("0", "1"):
                key = scale, api, sweep
                subset = design.primary
                primary, vs_packed = design.pairs[:2]
                comparison = dict(
                    campaign=campaign,
                    scale=scale,
                    api=api,
                    sweep=sweep,
                    target=subset,
                    contrast=primary,
                    packed=vs_packed,
                )
                for label, subset_name, pair in (
                    ("primary", subset, primary),
                    ("target_F", subset, vs_packed),
                    ("synthetic_F", "synthetic", vs_packed),
                    ("cargo_F", "cargo", vs_packed),
                ):
                    r = rows[(*key, subset_name, pair)]
                    for metric in ("gm", "faster", "slower", "gm_p99", "gm_worker_rss"):
                        comparison[f"{label}_{metric}"] = r[metric]
                yield comparison


def verify_campaign(name, entry, raw, answers=None, tests=False):
    study = name.split("-")[0]
    proof, bundle, receipts, calls = inputs(raw)
    refs = audit.references(bundle, answers)
    audit.gates(proof, refs, bundle, study)
    checked = audit.validate(refs, receipts, calls, study)
    results = derive(checked, study)
    check_tables(raw, results)
    check_archive(entry, results)
    count = 0
    if tests:
        from test_replay import mutations

        count = mutations(
            study,
            proof,
            bundle,
            refs,
            receipts,
            calls,
            raw,
            results,
            check_tables,
            entry,
            check_archive,
        )
    return checked, results, count


def report(name, results, count):
    summary = decode(results["summary.json"])
    print(f"{name} verified 864 diagnostic and 6,912 timed calls. All archived tables match.")
    if count:
        print(f"Rejected {count} mutations.")
    print(
        f"Across all contrasts, {summary['all_contrast_wins']} faster, {summary['all_contrast_ties']} tied,"
        f" {summary['all_contrast_losses']} slower."
    )
    for row in comparisons(name, results):
        if row["scale"] == "large":
            print(
                f"Large {row['target']} {row['api']} pass {row['sweep']} "
                f"  {row['contrast']} {float(row['primary_gm']):.5f}"
                f"  {row['packed']} {float(row['target_F_gm']):.5f}"
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--campaign", choices=CAMPAIGNS, help="check a single campaign")
    parser.add_argument("--answers", type=Path, help="optional companion answer kit root")
    parser.add_argument("--output", type=Path, help="expand receipts and tables into a NEW folder")
    parser.add_argument(
        "--self-test", action="store_true", help="also require rejection of mutations"
    )
    args = parser.parse_args()
    verify_files(ROOT, ROOT_FILES)
    catalogue = decode((ROOT / "campaigns.json").read_bytes())
    check(tuple(catalogue) == CAMPAIGNS, "campaign inventory")
    check(len({e["packet_sha256"] for e in catalogue.values()}) == 4, "reused packet")
    stored = (ROOT / "comparisons.tsv").read_bytes()
    check(len(stored.splitlines()) == 33, "comparison matrix dimensions")
    names = [args.campaign] if args.campaign else CAMPAIGNS
    if args.output:
        args.output.mkdir()
    for name in names:
        entry = catalogue[name]
        check(
            set(entry) == {"packet_sha256", "tables_sha256", "summary"},
            "unexpected catalogue fields",
        )
        digest = entry["packet_sha256"]
        check(isinstance(digest, str) and len(digest) == 64, "missing packet digest")
        raw = load(ROOT / name, digest)
        checked, results, count = verify_campaign(name, entry, raw, args.answers, args.self_test)
        rows = scores.tsv(list(comparisons(name, results)))
        first = 1 + 8 * CAMPAIGNS.index(name)
        lines = stored.splitlines(keepends=True)
        check(
            lines[0] + b"".join(lines[first : first + 8]) == rows,
            "packed control comparison matrix",
        )
        if args.output:
            expand(args.output / name, raw, checked)
            (args.output / name / "comparisons.tsv").write_bytes(rows)
        report(name, results, count)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, OSError, TypeError, EOFError, IndexError) as exc:
        raise SystemExit(f"Replay rejected. {exc}") from exc
