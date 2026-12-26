"""Create a separate W1 roster from four completed gap_pack archives in collection order."""

import argparse
from pathlib import Path

from . import gap_cache, gap_compare
from audit_pack import LIMITS, STORE, encoded, ordered, require, same, sha
from owned_protocol import CGROUP
from prepare import digest

# The original gap_pack format has a worker revision field, but no collector field.
COLLECTOR = "5a491dde106e8357455ea61f57ec193e1d8e1477"
COLLECTOR_RUN = "221152e3f0c915760bd2a18e93af04f470e79a79a501439ba850ffc3de955082"
FIRST = dict(receipt_sha256="5ad557ceec7f4e0952b386f4dd42c6d58bbf91901483a1db69e6891ae0b27c79",
             samples_sha256="448358cc12a7f6a7d0e1328d27a52a23ff35e730f19f18aac19d16d2fccb6813",
             coverage_sha256="7405aee453472f8aefc00c446d7424ec8e4f71de7ff7f257c5841ec46e7be865")
BUDGET = dict(LIMITS, cgroup_v2=CGROUP, rayon_num_threads="4", memory_mib=1024, cache_mib=6144,
              manifest_sha256=STORE, stats=False)
FIELDS = ("archive_sha256", "receipt_sha256", "samples_sha256", "coverage_sha256", "cgroups_sha256")


def roster(packs):
    binding = gap_compare.bind(packs, [c.key for c in ordered("full")])
    require(same(binding["requested"], {"A": {}, "P": gap_compare.TREATMENT}), "wrong W1 treatment")
    settings = binding["settings"]
    require(all(settings.get(k) == v for k, v in BUDGET.items()), "wrong W1 limits or base")
    require(all(packs["A-ids"][k] == v for k, v in FIRST.items()), "different stock IDs sweep")
    gap_cache.cohort(packs)
    slots = {}
    for name, pack in packs.items():
        mode = name.split("-")[1]
        require(all(sha(pack[field]) for field in FIELDS), "missing W1 commitments")
        slots[name] = dict(source_revision=pack["source_revision"], worker_sha256=pack["config"]["binaries"][mode],
                           **{field: pack[field] for field in FIELDS})
    return dict(format="wdbench-w1-roster-v1", external_collector_revision=COLLECTOR,
                external_run_py_sha256=COLLECTOR_RUN, reference_sha256=gap_compare.V3,
                query_manifest_sha256=settings["query_manifest_sha256"],
                store_manifest_sha256=settings["manifest_sha256"], boot_sha256=settings["boot_sha256"],
                requested=binding["requested"], slots=slots)


def read(paths):
    return {key: gap_compare.load(path) for key, path in zip(gap_compare.ORDER, paths, strict=True)}


def locked(paths, file, expected):
    raw = file.read_bytes()
    require(digest(raw) == expected, "different W1 roster digest")
    packs = read(paths)
    require(raw == encoded(roster(packs)), "archives differ from locked W1 roster")
    return packs


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("archives", type=Path, nargs=4, metavar="PACK", help=", ".join(gap_compare.ORDER))
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args(argv)
    raw = encoded(roster(read(args.archives)))
    with args.output.open("xb") as stream:
        stream.write(raw)
    print(digest(raw))


if __name__ == "__main__":
    main()
