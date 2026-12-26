"""Optional private-holder extraction. Emit only the frozen, independently reviewed public projection."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

W5 = "a42ed2f3457782ab2bcbce85ae5191d2bed6e802265c48e6692c9c117603da03"
J71 = "d7aec43e4a04676959c74a06197b0e31528f229e19d6db117db0bd84cb0d603e"
FILES = ("receipt.json", "samples.jsonl", "coverage.json", "summary.json", "cgroups.jsonl")
MODES = {"ids": "i", "http": "h"}
MODULES = {"mod.rs": "bgp", "product/mod.rs": "product", "product/diagonal.rs": "diagonal",
           "flat/mod.rs": "flat"}


def locked(path, pin):
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != pin:
        raise ValueError("private evidence digest mismatch")
    return raw


def extract(name, root, audit, traces):
    tags = {}
    for tag, run in audit["runs"].items():
        mode, guard = tag.split("/")
        path = root / f"guard-{name}{MODES[mode]}-{guard}-01"
        files = {k: locked(path / k, run["files"][k]) for k in FILES}
        rows = {}
        for row in map(json.loads, files["samples.jsonl"].splitlines()):
            key = row["case"]
            trace = row["trace"]
            pin = trace["signature_sha256"]
            projection = {k: trace[k] for k in ("plans", "handoffs", "batches", "physical")}
            if trace["error"] or traces.setdefault(pin, projection) != projection or key in rows:
                raise ValueError("trace error, collision or duplicate")
            answer = [*row["typed"], row.get("blank_nodes", 0)] if "typed" in row else None
            checked = audit["cases"][key]["observations"][tag]
            if (answer != checked["answer"] or row["status"] != checked["status"]
                    or pin != checked["trace"]["signature_sha256"]):
                raise ValueError("private comparison discrepancy")
            rows[key] = [row["status"], answer, pin]
        tags[tag] = dict(files=run["files"], observations=rows)
    return dict(binary_manifest_sha256=audit["manifest_sha256"], binaries=audit["binaries"],
                rust_sha256={MODULES[k]: v for k, v in audit["code_sha256"].items()}, runs=tags)


def release(args):
    old = json.loads(locked(args.first, W5))
    combined = json.loads(locked(args.second, J71))
    new = combined["joint"]
    if (combined["w5_sha256"] != W5 or old["base"] != new["base"] or old["flags"] or new["flags"]
            or old["source_revision"] != new["collector_revision"]
            or old["source_checks_sha256"] != new["source_checks_sha256"]):
        raise ValueError("mismatched collections")
    pair = combined["W5_to_J71"]
    traces = {}
    return dict(
        format="wd-guards-01", audits=dict(W5=W5, J71=J71), collector=old["source_revision"],
        staged_sha256=old["source_checks_sha256"], j71_engine=new["engine_revision"],
        j71_base=new["engine_lineage_base"], same_boot=pair["same_boot"], same_kernel=pair["same_kernel"],
        controls=old["base"], answers={k: row["expected"] for k, row in old["cases"].items()},
        builds={"W5": extract("W5", args.w5_root, old, traces), "J71": extract("J71", args.j71_root, new, traces)},
        traces=traces)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("first", "second", "w5_root", "j71_root"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    sys.stdout.write(json.dumps(release(args), indent=2) + "\n")


if __name__ == "__main__":
    main()
