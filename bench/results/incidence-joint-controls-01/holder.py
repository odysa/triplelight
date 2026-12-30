"""Private staging only. Never copy a directory or arbitrary diagnostic text."""
import re
from types import SimpleNamespace

import driver
import release
import spec
from exchanges import project
from records import CENSUS, FAILURE, canonical, digest, manifest, pin, read, require, scan

PRIVATE = ("mode position key scope expected attempted sent status http_code ids_ns rows bytes "
           "grade reason value strategies bgp_out_sum invalid_lines capture_ns query body_sha256 receipt").split()


def census(folder, external):
    listing = read(folder/"SHA256SUMS", pin(external))
    require({p.name for p in folder.iterdir()} == {*CENSUS, "SHA256SUMS"}, "unexpected census material")
    records = {name: read(folder/name) for name in CENSUS}
    require(manifest(records) == listing, "census inventory")
    return records


def exception(path, external):
    text = read(path, pin(external), 65536).decode("utf-8")
    lines = re.sub(r"\x1b\[[0-9;]*m", "", text).strip().splitlines()
    require(lines and lines[-1].strip() == FAILURE, "unrecognized census error")
    return (FAILURE+"\n").encode()


def api(args, source_kits):
    root = args.kits.resolve(strict=True)
    release.verify(root, source_kits, standalone=False)
    oracle = root/release.OLD
    requests = spec.cases(oracle)
    anchors = SimpleNamespace(kit=release.PINS[release.API], ids_sha=pin(args.ids_sha),
                              http_sha=pin(args.http_sha), build_pin=args.build_pin)
    if args.build_pin is not None:
        pin(args.build_pin)
    receipt = args.api.resolve(strict=True)
    review, bodies = driver.replay(receipt, requests, oracle, anchors, pin(args.api_pin))
    require(review["accepted"] is True and review["assigned"] == 318
            and review["agreement"] == {"both_match": 159}
            and all(review["api"][m]["grades"] == {"match": 159} for m in ("ids", "http")),
            "different historical run")
    listing = read(receipt/"EVIDENCE.sha256", args.api_pin)
    names = {line[66:]: line[:64] for line in listing.decode("ascii").splitlines()}
    private = read(receipt/"positions.tsv", pin(names["positions.tsv"]))
    return project(scan(private, PRIVATE), bodies)


def extract(args, source_kits):
    require(not args.first.samefile(args.retry), "two separate historical census folders required")
    first = census(args.first, args.first_pin)
    second = census(args.retry, args.retry_pin)
    require(first == second and args.first_pin == args.retry_pin, "different census outputs")
    records = {
        "protocol": "incidence-joint-controls-01",
        "kits": release.PINS,
        "failed_census": dict(outcome="failed_after_write", files_sha256=args.first_pin,
                              stderr_sha256=args.stderr_pin),
        "corrected_census": dict(outcome="completed", files_sha256=args.retry_pin),
        "api": dict(evidence=args.api_pin, ids=args.ids_sha, http=args.http_sha, build=args.build_pin),
    }
    return {**second, "original-error.txt": exception(args.stderr, args.stderr_pin),
            "history.json": canonical(records), "exchanges.tsv": api(args, source_kits)}
