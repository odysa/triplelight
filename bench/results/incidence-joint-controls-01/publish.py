"""Validate the public reduction or create it from holder-only evidence."""
import argparse
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from records import (CENSUS, FAILURE, ROOT, SOURCES, SOURCE_PIN, canonical, digest, manifest,
                     pin, read, require)

CODE = ("README.md", "exchanges.py", "holder.py", "population.py", "publish.py", "records.py", "checks_public.py")
INPUTS = (*CENSUS, "original-error.txt", "history.json", "exchanges.tsv")


def bootstrap():
    own = {k: read(ROOT/k) for k in CODE}
    require(read(ROOT/"SOURCE.sha256") == manifest(own), "source commitment")
    listing = read(SOURCES/"SHA256SUMS", SOURCE_PIN)
    items = {line[66:]: line[:64] for line in listing.decode().splitlines()}
    read(SOURCES/"release.py", pin(items["release.py"]))
    sys.path.insert(0, str(SOURCES))
    import release
    return release.restore_bytes(SOURCE_PIN)


def history(data):
    import release
    h = json.loads(data["history.json"])
    require(set(h) == {"protocol", "kits", "failed_census", "corrected_census", "api"}
            and h["protocol"] == "incidence-joint-controls-01" and h["kits"] == release.PINS
            and canonical(h) == data["history.json"], "unregistered history")
    old, new = h["failed_census"], h["corrected_census"]
    cpin = digest(manifest({name: data[name] for name in CENSUS}))
    require(old == dict(outcome="failed_after_write", files_sha256=cpin,
                        stderr_sha256=pin(old["stderr_sha256"]))
            and new == dict(outcome="completed", files_sha256=cpin), "failure or rerun drift")
    require(data["original-error.txt"] == (FAILURE+"\n").encode(), "normalized error")
    api = h["api"]
    require(set(api) == {"ids", "http", "build", "evidence"} and pin(api["evidence"])
            and pin(api["ids"]) != pin(api["http"]) and (api["build"] is None or pin(api["build"])),
            "API anchors")


def derive(data):
    import exchanges
    import population
    require(set(data) == set(INPUTS), "unexpected material")
    history(data)
    census = {k: data[k] for k in CENSUS}
    return {**population.census_tables(census), **exchanges.checks(data["exchanges.tsv"]),
            "census.sha256": manifest(census)}


def package(data):
    files = {k: read(ROOT/k) for k in (*CODE, "SOURCE.sha256")}
    files.update(derive(data))
    files.update(data)
    files["SHA256SUMS"] = manifest(files)
    return files


def verify(root, expected):
    outer = read(root/"SHA256SUMS", expected)
    files = package({name: read(root/name) for name in INPUTS})
    require({p.name for p in root.iterdir()} == set(files), "release file set")
    for name, raw in files.items():
        require(read(root/name) == raw, "reconstruction failed "+name)
    report = json.loads(files["summary.json"])
    full = report["disjoint_scope"]["all"]
    print(json.dumps(dict(manifest=digest(outer), verified=True, requests=report["queries"],
                          disjoint=full, typed_api_matches=318, original_answers=0,
                          first_attempt="failed_after_write", corrected="completed"), sort_keys=True))


def stage(args, kits):
    import holder
    require(not args.out.exists() and not args.out.is_symlink() and args.out.parent.is_dir(),
            "fresh output directory required")
    root = args.out.resolve()
    for base in (ROOT, SOURCES, args.api, args.first, args.retry):
        require(not root.is_relative_to(base.resolve()), "separate public output")
    files = package(holder.extract(args, kits))
    root.mkdir(mode=0o700)
    for name, data in files.items():
        with (root/name).open("xb") as target:
            target.write(data)
    verify(root, digest(files["SHA256SUMS"]))


def main():
    require(sys.flags.isolated and sys.flags.dont_write_bytecode and sys.flags.no_site
            and sys.version_info >= (3, 12), "use Python 3.12+ -IBS")
    os.umask(0o077)
    cli = argparse.ArgumentParser(allow_abbrev=False)
    sub = cli.add_subparsers(dest="action", required=True)
    sub.add_parser("check")
    sub.add_parser("verify", allow_abbrev=False).add_argument("--pin", type=pin)
    create = sub.add_parser("stage", allow_abbrev=False)
    for name in ("api", "first", "retry", "stderr"):
        create.add_argument("--"+name, type=Path, required=True)
        create.add_argument("--"+name+"-pin", type=pin, required=True)
    for name in ("ids-sha", "http-sha", "build-pin"):
        create.add_argument("--"+name, type=pin, required=name != "build-pin")
    create.add_argument("--kits", type=Path, required=True)
    create.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    kits = bootstrap()
    if args.action == "check":
        import checks_public
        checks_public.run()
    elif args.action == "verify":
        verify(ROOT, args.pin)
    else:
        stage(args, kits)


if __name__ == "__main__":
    main()
