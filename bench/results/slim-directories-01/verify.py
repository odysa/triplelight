#!/usr/bin/env python3
"""Check both standalone releases and their separation, never combine timing observations."""
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import normalize


def main():
    studies = [normalize.replay_module(HERE / profile) for profile in ("historical", "revision5")]
    original, replica = studies
    original.manifest(HERE, HERE / "SHA256SUMS")
    sessions = []
    for module in studies:
        module.manifest(module.HERE, module.HERE / "SHA256SUMS")
        module.require(module.HERE.name == module.PROFILE, "wrong treatment label")
        source = module.read(module.DATA / "context.json")["source_manifests"]
        module.require(source == normalize.PROFILES[module.PROFILE], "wrong source commitments")
        tables = normalize.verify_tables(module)
        sessions.append({x["index_sha256"] for x in module.lines(module.DATA / "sessions.jsonl")})
        print(module.PROFILE, normalize.pin(module.HERE / "SHA256SUMS"))
        print("  Verified 50 builds, 50 verifier exits and 4,608 answer matches against ARQ.")
        builds = next(x for x in tables["build_contrasts"] if x[:2] == ["offsets", "unset"])
        print(f"  Build offsets/unset {builds[2]:.5f}   slower {builds[3]}/10 blocks")
        for x in tables["contrasts"]:
            if x[2:4] == ["reuse", "offsets"]:
                print(f"  {x[0]} {x[1]} reuse/offsets {x[4]:.5f}   slower {x[8]}/12 blocks and {x[9]}/192 calls")
    require = original.require
    require(all(len(s) == 72 for s in sessions) and sessions[0].isdisjoint(sessions[1]),
            "overlapping query indexes")
    for api in original.APIS:
        require(original.BINARIES["clean_" + api] == replica.BINARIES["clean_" + api] and
                original.BINARIES["patched_" + api] != replica.BINARIES["patched_" + api],
                "wrong binary relationship")
    for name in ("images.json", "plan.json"):
        require((original.DATA / name).read_bytes() == (replica.DATA / name).read_bytes(),
                "build registration or image difference")
    require(original.JENA_SEAL == replica.JENA_SEAL, "different ARQ receipts")
    print("Image inventories agree. Candidate binaries differ. Session index hashes are disjoint.")


if __name__ == "__main__":
    main()
