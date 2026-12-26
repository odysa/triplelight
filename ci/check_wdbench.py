"""Check the public parts of WDBench registrations that otherwise require the private query checkout."""

from bench.vldb.wdbench import blank_reference, blank_sensitivity, hdt_pairs
from audit_pack import parse, require
from prepare import digest


def registration(path, expected):
    raw = path.read_bytes()
    require(digest(raw) == expected, f"changed registration for {path.parent.name}")
    return parse(raw)


def main():
    primary = registration(blank_reference.PLAN, blank_reference.REGISTRATION)
    sensitivity = registration(blank_sensitivity.ROOT / "registration.json", blank_sensitivity.REGISTRATION)
    pairs = registration(hdt_pairs.PLAN, hdt_pairs.REGISTRATION)
    require(
        sensitivity["primary_registration"] == pairs["primary_plan"] == blank_reference.REGISTRATION
        and sensitivity["graph"] == pairs["graph"] == primary["graph"],
        "WDBench registrations disagree on the primary or graph",
    )
    targets = {k: v for k, v in primary["targets"].items() if v["witness"] == "hdt_path_count"}
    require(sensitivity["targets"] == targets, "changed path-first sensitivity cohort")
    sources = {str(path.relative_to(hdt_pairs.java.BENCH)): path for path in hdt_pairs.scope.SOURCES}
    require(sources.keys() == pairs["source_sha256"].keys(), "changed HDT pair verifier source set")
    for name, path in sources.items():
        require(digest(path.read_bytes()) == pairs["source_sha256"][name], f"changed HDT source {name}")


if __name__ == "__main__":
    main()
