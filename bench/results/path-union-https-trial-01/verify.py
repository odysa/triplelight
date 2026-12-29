"""Regenerate one corrected campaign and recover its original portable plans."""

import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from restore import FIXTURES, KITS, checked, digest, manifest, original, prefixes, require, restore

REGISTRATIONS = "20204f1d8e0312900b2a0af3b35536697b80fb04542fdb007c683312c29e84b9"
FAN = "169ca05ad920325d5ed63eb2d737ac8701bf4f1fa6df86c9d18e788e415d326a"
AGE = "710b25ecdc194c0a27a58270acdf15fbae6da0de24c68d5a05d18c4a63e3fb01"


def inventory():
    names = ("README.md", "registrations.json", "restore.py", "test_restore.py", "verify.py", "verify.sh")
    data = {name: (HERE / name).read_bytes() for name in names}
    require(manifest(data) == (HERE / "SHA256SUMS").read_bytes(), "trial inventory")


def predecessor(root, pair):
    if pair == "KG":
        source = json.loads(checked(root / "path-union-gabow-01" / "record.json", FAN))
        return source["binaries"], {k: v["portable"] for k, v in source["profiles"].items()}
    source = json.loads(checked(root / "path-union-age-trial-01" / "plans.json", AGE))
    return {key: source["programs"][key] for key in pair.lower()}, source[pair[1]]["portable"]


def recover(raw, profile):
    """Hash inverse-transformed whole rows. Bound the additional working set."""
    rules = prefixes(profile)
    source = BytesIO(raw)
    result = sha256()
    while lines := source.readlines(256 << 10):
        block = b"".join(lines)
        restored = block
        for old, new in rules:
            require(old not in block, "namespace collision")
            restored = restored.replace(new, old)
        result.update(restored)
        for old, new in rules:
            restored = restored.replace(old, new)
        require(restored == block, "IRI round trip")
    return result.hexdigest()


def portable(plan, before, graph, cases):
    prior = dict(plan, kit=before)
    profile = plan["profile"]
    if profile in FIXTURES:
        for key, raw, (old, new) in zip(("graph", "cases"), (graph, cases), FIXTURES[profile],
                                        strict=True):
            require(plan[key] == new and digest(raw) == new and recover(raw, profile) == old,
                    profile + " " + key + " bytes")
            prior[key] = old
    return prior


def replay(pair, results, kit):
    pins = json.loads(checked(HERE / "registrations.json", REGISTRATIONS))[pair]
    programs, previous = predecessor(results, pair)
    before = {k: digest(raw) for k, raw in original(results, pair).items()}
    sys.path.insert(0, str(kit))
    import protocol as p

    require(digest((kit / "SHA256SUMS").read_bytes()) == KITS[pair][1], "wrong campaign")
    bins = {key: {api: {"path": f"{key}/{name}", "sha": programs[key][api]}
                  for api, name in p.APIS.items()} for key in pair.lower()}
    require(previous.keys() == p.PROFILE.keys() == pins["portable"].keys(), "profile coverage")
    calls = 0
    for profile in p.PROFILE:
        current, graph, cases = p.experiment(profile, bins)
        require(digest(p.wire(current)) == pins["portable"][profile], "corrected plan")
        old = portable(current, before, graph, p.wire(cases))
        require(digest(p.wire(old)) == previous[profile], "original plan")
        if profile == "nested":
            import witness
            require(p.wire(witness.derive(graph, cases)) == (kit / "predictions.json").read_bytes(),
                    "registered forecasts")
        calls += current["assigned"]
        del graph
    print(f"{pair} matched both sets of portable plans and {calls:,} assignments.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pair", choices=KITS)
    parser.add_argument("--results", type=Path, default=HERE.parent)
    parser.add_argument("--tests", action="store_true", help="also run the restored driver's tests")
    args = parser.parse_args()
    inventory()
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "drivers"
        restore(args.results, out)
        replay(args.pair, args.results, out / args.pair)
        if args.tests:
            subprocess.run([sys.executable, "-IBS", "-Werror", str(out / args.pair / "tests.py")],
                           check=True)
