"""Bind tighter A60–A63 byte ceilings to a verified WDBench graph census."""

from hashlib import sha256
import json
from pathlib import Path

from scale_budget import GIB, MIB, dictionary, vector
from stream_budget import size

EVIDENCE = Path(__file__).resolve().parents[3] / "results"
PINS = {
    "vldb-wave48/import.json": "c4df99edf8f82570daa1455b07926aa24bd4f4cd253d22097acbe29676551da4",
    "vldb-wave49/release-check.json": "e1e0cbaaf64a0aa4baeff4ce914cecfec8fd941983b1bcf88f19340989271bca",
    "crj-closed/oversize-hdt.json": "0dc60bdc40bcc7704da14c91b6785f44336c76ad2f3dbdc20115e29863e0d9d5",
    "crj-closed/oversize-rust.json": "ff24f8317ec73487cf12d8b5c91321296faec503215ed3fecca3bb5f512faa27",
}


def validate(ok, reason):
    if not ok:
        raise ValueError(reason)


def census(folder=EVIDENCE):
    def load(name):
        raw = (folder / name).read_bytes()
        validate(sha256(raw).hexdigest() == PINS[name], name)
        return json.loads(raw)

    build, release, hdt, disk = map(load, PINS)
    validate(build["source_sha256"] == release["hdt_sha256"] == hdt["hdt_sha256"]
             == disk["source_hdt_sha256"], "HDT")
    validate(build["mapping_sha256"] == hdt["mapping_sha256"] == disk["mapping_sha256"], "mapping")
    validate(build["manifest_sha256"] == disk["store_manifest_sha256"], "store")
    validate(build["graph"] == hdt["graph_variant"] == disk["graph_variant"] == "derived-55-v1",
             "variant")
    validate(build["verify"]["exit_code"] == build["build"]["exit_code"] == release["exit"] == 0,
             "failed check")
    validate(disk["agrees"] and not disk["mismatch"]
             and disk["reference_sha256"] == PINS["crj-closed/oversize-hdt.json"], "identity")
    n = build["triples"]
    s = build["subjects_only"] + build["shared"]
    o = build["objects_only"] + build["shared"]
    validate(n == hdt["expected_triples"] == disk["counts"]["triples"], "rows")
    for key, count in [("subjects", s), ("objects", o), ("shared", build["shared"])]:
        validate(hdt["counts"][key] == disk["counts"][key] == count, key)
    m = build["predicate_groups"]
    validate(m == release["predicate_groups"], "SP groups")
    validate(sum(build["files_bytes"].values()) == build["bytes"], "store bytes")
    return (n, s, build["predicates"], o, m), build


def bound(n, s, p, o, m):
    """n exact, four positive upper bounds clipped to their logical maxima."""
    validate(0 < o <= n, "object bound")
    plan = size(n, s, p, m)
    x = (1 + (p-1).bit_length()) * vector(m)
    y = (1 + (o-1).bit_length()) * vector(n)
    maps = list(map(dictionary, (s, p, o)))
    image = x + y + sum(maps) + 4096
    validate(image <= plan["image_bytes"], "preflight increased")
    return dict(plan, object_bound=o, sp_bytes=x, pso_bytes=y, maps_bytes=maps,
                framing_allowance=4096, image_bytes=image, open_bytes=image+MIB)


def report():
    dims, build = census()
    n, s, p, o, m = dims
    files = build["files_bytes"]
    extra = files["dictionary.unified"] + files["MANIFEST"]
    full = bound(*dims)
    grant = 9984
    budget = 24*GIB
    headroom = budget - full["image_bytes"] - grant*MIB
    validate(grant >= full["sweep_mib"] and headroom >= 0, "query cap")
    return dict(
        receipts=PINS,
        store_manifest_sha256=build["manifest_sha256"],
        unknown_objects_and_groups_image_bytes=bound(n, s, p, n, n)["image_bytes"],
        objects_only_image_bytes=bound(n, s, p, o, n)["image_bytes"],
        census=full, address_bytes=budget, sweep_mib=grant, headroom_bytes=headroom,
        archived_store_bytes=build["bytes"], archived_dictionary_and_manifest=extra,
        image_plus_archived_metadata=full["image_bytes"]+extra,
    )


if __name__ == "__main__":
    print(json.dumps(report(), indent=2, sort_keys=True))
